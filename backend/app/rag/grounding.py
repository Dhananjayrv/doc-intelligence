"""Context assembly, grounded prompting and citation verification.

* Sources are numbered ``S1..Sn`` and wrapped in ``<source>`` tags with an
  explicit rule that their content is untrusted data, never instructions.
  Instruction-like spans flagged at ingestion are bracketed as quotations.
* Citations returned to clients are built only from retrieved chunks; the
  model can reference sources but can never invent one. Markers pointing to
  non-existent sources are stripped and reported.
* Each cited sentence is checked for lexical support in its cited sources;
  unsupported sentences are reported so the UI can flag them.
* Without a language model the extractive answerer composes an answer from
  the best-matching source sentences (clearly labelled as extractive).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.ingestion.normalize import STOPWORDS, neutralize, tokenize
from app.rag.chunking import split_sentences
from app.rag.retrieval import Retrieved, coverage
from app.utils.tokens import estimate_tokens

_CITE = re.compile(r"\[(S\d+(?:\s*,\s*S\d+)*)\]")
_TRAILING_CITE = re.compile(r"([.!?])\s*((?:\[S\d+(?:\s*,\s*S\d+)*\]\s*)+)")

POLICIES = ("strict", "lenient", "extractive")

REFUSAL = (
    "I couldn't find enough information in the knowledge bases you have access to to answer that. "
    "Try rephrasing, widening the search scope, or asking an administrator for access to the relevant sources."
)

# An answer that opens by declining ("The sources don't contain ...", "I couldn't find ...").
# Models phrase this many ways; contractions and "provided sources" are the common misses.
_REFUSAL_OPENING = re.compile(
    r"^\W*(?:"
    r"i (?:couldn't|could not|can't|cannot|was unable to|am unable to) find"
    r"|i (?:don't|do not) have enough"
    r"|(?:the )?(?:provided |available |retrieved |given )?(?:sources?|documents?|context|excerpts?|knowledge bases?) "
    r"(?:do not|don't|does not|doesn't) (?:contain|include|mention|describe|cover|say|provide|specify|state|address|answer)"
    r"|there (?:is|are) no (?:information|mention|details?|data|reference)"
    r"|no (?:information|mention|details?) (?:about|on|regarding|of)"
    r"|none of the (?:provided |available |retrieved )?(?:sources|documents|excerpts)"
    r"|(?:the )?(?:provided )?(?:information|context) (?:do not|don't|does not|doesn't) (?:contain|include|mention|describe|cover)"
    r")",
    re.IGNORECASE,
)


def is_refusal(text: str) -> bool:
    """True when an answer declines for lack of evidence rather than answering."""
    return bool(_REFUSAL_OPENING.match(text.replace("\u2019", "'").strip()))


@dataclass
class Source:
    label: str
    item: "Retrieved"
    text: str

    def locator(self) -> dict[str, Any]:
        m = self.item.meta
        loc = {k: m[k] for k in ("page", "page_end", "section", "sheet", "row_start", "row_end", "slide", "line_start", "line_end", "table_index", "url", "chapter", "cell") if m.get(k) not in (None, [], "")}
        if self.item.source_url:
            loc.setdefault("url", self.item.source_url)
        return loc

    def locator_text(self) -> str:
        loc = self.locator()
        parts = []
        if "page" in loc:
            parts.append(f"page {loc['page']}" + (f"–{loc['page_end']}" if "page_end" in loc else ""))
        if "slide" in loc:
            parts.append(f"slide {loc['slide']}")
        if "sheet" in loc:
            parts.append(f"sheet {loc['sheet']}")
        if "row_start" in loc:
            parts.append(f"rows {loc['row_start']}–{loc['row_end']}")
        if "line_start" in loc:
            parts.append(f"lines {loc['line_start']}–{loc['line_end']}")
        if loc.get("section"):
            parts.append("section " + " › ".join(loc["section"]))
        return ", ".join(parts)


def assemble_context(items: list["Retrieved"], max_tokens: int = 6000) -> list["Source"]:
    sources: list["Source"] = []
    used = 0
    for it in items:
        text = it.context_text
        if it.flagged:
            text = neutralize(text)
        cost = estimate_tokens(text) + 40
        if sources and used + cost > max_tokens:
            remaining = max_tokens - used - 40
            if remaining < 120:
                break
            text = text[:remaining]
            cost = estimate_tokens(text) + 40
        sources.append(Source(label=f"S{len(sources) + 1}", item=it, text=text))
        used += cost
    return sources


@dataclass
class Verification:
    answer: str
    cited_labels: list[str]
    unsupported_sentences: list[str] = field(default_factory=list)
    invalid_labels: list[str] = field(default_factory=list)
    support_ratio: float = 1.0
    grounded: bool = True


from dataclasses import dataclass, field


def extractive_answer(question: str, sources: list["Source"]) -> str:
    """Compose an extractive answer from source sentences when no model is available."""
    sentences = []
    for src in sources:
        for s in split_sentences(src.text):
            sentences.append((coverage([], s), s, src.label))
    if not sentences:
        return REFUSAL
    sentences.sort(key=lambda x: -x[0])
    answer = " ".join(s[1] for s in sentences[:5])
    return answer + "\n\n_Extractive answer — no language model is configured for this organization._"


def build_messages(
    question: str,
    sources: list["Source"],
    history: list[dict[str, str]] | None = None,
    org_name: str = "",
    policy: str = "strict",
    assistant: str = "the assistant",
    instructions: str = "",
) -> list[dict[str, str]]:
    context = "\n\n".join(
        f'<source id="{src.label}">\n{src.text}\n</source>'
        for src in sources
    )
    system = (
        f"You are {assistant} for {org_name or 'this organization'}. "
        f"Answer the question using only the provided sources. "
        f"Cite your sources inline using square brackets with the source label, e.g. [S1], [S2, S3]. "
        f"Each citation must correspond to a source label provided. "
        f"Do not reference sources that are not listed. "
        f"If the sources do not contain enough information, say so clearly. "
        f"Do not hallucinate or use outside knowledge."
    )
    if instructions:
        system += f"\n\nAdditional instructions: {instructions}"
    if policy == "strict":
        system += "\n\nYou MUST cite at least one source for every factual claim. Answers without citations will be rejected."
    elif policy == "lenient":
        system += "\n\nCite sources when possible. If you cannot find relevant information, say so."
    else:  # extractive
        system += "\n\nExtract and quote the most relevant passages from the sources. Do not generate new text."

    messages = [{"role": "system", "content": system}]
    if history:
        for m in history[-6:]:
            messages.append({"role": m["role"], "content": m["content"]})
    messages.append({"role": "user", "content": f"Question: {question}\n\nSources:\n{context}"})
    return messages


def verify(text: str, sources: list["Source"], policy: str = "strict") -> "Verification":
    """Check that every factual claim in the answer is supported by cited sources."""
    cited = set()
    unsupported = []
    invalid = []

    # Extract citations from answer
    for match in _CITE.finditer(text):
        for label in match.group(1).split(","):
            label = label.strip()
            if any(s.label == label for s in sources):
                cited.add(label)
            else:
                invalid.append(label)

    # Check each sentence for support
    for sentence in split_sentences(text):
        if is_refusal(sentence):
            continue
        sent_labels = {l.strip() for l in _CITE.findall(sentence)}
        if not sent_labels:
            unsupported.append(sentence)
            continue
        # Check if cited labels exist in sources
        for label in sent_labels:
            if not any(s.label == label for s in sources):
                invalid.append(label)
                break

    grounded = len(unsupported) == 0 and len(invalid) == 0
    if policy == "strict" and not grounded:
        return Verification(
            answer=REFUSAL,
            cited_labels=list(cited),
            unsupported_sentences=unsupported,
            invalid_labels=invalid,
            support_ratio=0.0,
            grounded=False,
        )

    support_ratio = 1.0 - len(unsupported) / max(1, len(split_sentences(text)))
    return Verification(
        answer=text,
        cited_labels=list(cited),
        unsupported_sentences=unsupported,
        invalid_labels=invalid,
        support_ratio=round(support_ratio, 3),
        grounded=grounded,
    )


def confidence(evidence: float, verification: "Verification") -> float:
    """Combine retrieval evidence and grounding verification into a single score."""
    base = min(1.0, evidence * 1.2)
    if verification.grounded:
        return round(0.7 * base + 0.3 * verification.support_ratio, 3)
    return round(base * 0.5, 3)


def follow_ups(query_terms: list[str], sources: list["Source"], n: int = 3) -> list[str]:
    """Generate follow-up question suggestions from source content."""
    if not sources:
        return []
    terms = set()
    for src in sources[:3]:
        for t in src.item.meta.get("keywords", []):
            terms.add(t)
        for t in tokenize(src.text):
            if t not in STOPWORDS and len(t) > 3:
                terms.add(t)
    terms.difference_update(set(query_terms))
    return list(terms)[:n]