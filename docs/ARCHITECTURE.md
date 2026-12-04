# Architecture

**Enterprise Document Intelligence / Advanced RAG Assistant**

A multi-tenant, permission-aware Retrieval-Augmented Generation (RAG) platform:
organisations ingest documents, ask questions, and receive grounded answers with
traceable citations — only from content each user is authorized to access.

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         Enterprise Document Intelligence                     │
├─────────────────────────────────────────────────────────────────────────────┤
│  Frontend (Next.js 15)          │  Backend (FastAPI)                        │
│  ┌───────────────────────────┐  │  ┌────────────────────────────────────┐  │
│  │ Chat UI + Citations       │◀─┼──┤ /ask   /index   /documents         │  │
│  │ Document Upload/Manage    │  │  │ Ingestion Pipeline                 │  │
│  │ Admin Dashboard           │  │  │ Retrieval (Hybrid + Rerank)        │  │
│  └───────────────────────────┘  │  │ Generation (Citations + Guardrails)│  │
│                                 │  └──────────────┬─────────────────────┘  │
└─────────────────────────────────┘                 │                        │
                                                    ▼                        │
┌─────────────────────────────────────────────────────────────────────────────┤
│  PostgreSQL 16 + pgvector  │  Redis  │  MinIO/S3  │  LLM Providers         │
│  ┌──────────────────────┐   │         │            │  OpenAI, Anthropic,   │
│  │ Documents, Chunks,   │   │ Events  │  Original  │  Groq, Google, Ollama │
│  │ Embeddings, RBAC     │   │ Rate    │  Files     │                       │
│  │ Conversations,       │   │ Limit   │  Datasets  │                       │
│  │ Citations, Audit     │   │ Queue   │            │                       │
│  └──────────────────────┘   │ Jobs    │            │                       │
└─────────────────────────────┴─────────┴────────────┴───────────────────────┘
```

---

## Repository Layout

| Path | Contents |
|------|----------|
| `backend/app/config` | `pydantic-settings` configuration |
| `backend/app/db` | Declarative base, mixins, engine/session with tenant binding |
| `backend/app/models` | 15 tables: tenancy, RBAC, knowledge, chat, AI, platform |
| `backend/app/rbac` | Permission catalogue + predefined roles; authorization engine |
| `backend/app/api` | Dependencies (principal, org context), middleware, v1 routers |
| `backend/app/ingestion` | Type detection & validation, parsers, normalisation, pipeline job |
| `backend/app/rag` | Chunking, embeddings, pgvector/BM25 index, retrieval, grounding, answer engine |
| `backend/app/llm` | Provider abstraction: OpenAI, Anthropic, Groq, Google, Ollama, local |
| `backend/app/jobs` | PostgreSQL job queue, worker, scheduler, maintenance jobs |
| `backend/alembic` | Migrations: `0001_schema`, `0002_rls`, vector indexes |
| `backend/tests` | Tests against real PostgreSQL + pgvector (embedded) |
| `frontend/src` | Next.js app: design system, chat, documents, admin, settings |
| `deploy/` | Postgres init, Caddyfile, backup/restore |
| `docs/` | API guide, deployment, RAG evaluation, security |

---

## Multi-Tenancy

- Every tenant row carries `org_id`. **All tenant tables have Row-Level Security enabled and forced** with the policy `org_id = current_setting('app.current_org')`.
- Each transaction publishes its tenant context through `set_config(..., is_local => true)` in a SQLAlchemy `after_begin` hook, so the context is re-applied after every commit and can never leak to a pooled connection.
- The application connects as a **non-superuser, non-BYPASSRLS** role (`docintel_app`); the API refuses to start in production otherwise.
- Services also filter by `org_id` explicitly (defence in depth).

---

## Authorization Model

Two layers, both enforced server-side on every request:

1. **Capabilities** (30+ permissions) come from roles assigned to a user directly or via a team, at organisation or workspace scope, with optional expiry. Predefined roles: Owner, Admin, KB Manager, Developer, Analyst, Member, Read-Only.
2. **Resource privileges** (`none < read < write < manage`) on knowledge bases, documents, and API keys: implicit rules (owner, `kb.access_all`) combined with explicit grants to users, teams, departments, roles, workspaces or the whole organisation. **Deny grants cap the privilege and beat every allow, including admin access.** Grants can expire.

`Authorizer.access_scope()` computes, once per request, the readable knowledge bases. That scope is compiled into the SQL of every retrieval query, so unauthorized chunks are never fetched, scored, cited, cached or exported.

---

## Ingestion Pipeline

`upload → spool (size limit, SHA-256) → detect (extension + magic bytes, secrets/executables rejected) → store (object key per tenant) → Document + DocumentVersion → job`

The `ingest_document` job:
- Parse (PDF, DOCX, TXT, MD, HTML, CSV, XLSX, JSON)
- Normalise (NFKC, control/bidi characters, whitespace)
- Language detection
- Auto-tags
- Prompt-injection screening
- Chunk (recursive, semantic, markdown-aware, table-aware)
- Embed in batches with progress events
- Atomically replace the document's chunks/embeddings
- Emit `document.ingested`, `index.updated`, `pipeline.completed`

Parsers keep citation locators: PDF page, heading trail, Excel sheet + row range, slide, code line range, notebook cell, source URL.

---

## RAG Engine

Separate components: chunking, embeddings, pgvector/BM25 index, retrieval, reranking, context assembly, generation, citation verification, evaluation.

- **Vectors** live in `chunk_embeddings` with pgvector; HNSW indexes per dimension.
- **Sparse retrieval** is real Okapi BM25: PostgreSQL full-text (GIN, prefix matching) selects candidates; document frequencies, corpus size and average length are computed exactly over the *authorized* scope.
- **Hybrid fusion**: reciprocal-rank fusion (default) or weighted.
- **Reranking**: feature reranker (dense similarity, normalised BM25, IDF-weighted term coverage, proximity) — or Cohere / cross-encoder when configured.
- **MMR** diversification, **pseudo-relevance-feedback** query expansion, parent-child expansion, contextual compression.
- **Conversational RAG**: follow-ups condensed into standalone queries (LLM or term carry-over).
- **Grounding**: sources wrapped as untrusted data, instruction-like spans neutralised, model must cite `[S#]`; invented labels stripped and reported; each cited sentence checked for lexical support; insufficient evidence produces honest refusal without calling the model. Without a configured model the engine produces extractive answer; if model fails, falls back to extractive.

---

## Background Processing

PostgreSQL-backed queue (no Celery/Redis needed). Workers claim jobs with `FOR UPDATE SKIP LOCKED`, wake on `NOTIFY`, run handlers inside **tenant sessions** (RLS stays on), retry with exponential backoff + jitter, dead-letter after `max_attempts`. Idempotency keys prevent duplicate work. Scheduler (guarded by advisory lock) enqueues scheduled syncs. `JOB_BACKEND=embedded` runs worker inside API for single-node installs.

---

## Frontend

Next.js 15 App Router, TypeScript strict, Tailwind with CSS-variable design tokens (light/dark), Radix primitives, TanStack Query. Access token in memory; refresh token httpOnly SameSite=Strict cookie scoped to `/api/v1/auth`. Navigation derived from user's effective permissions; every action re-checked by API.

---

## Key Data Relationships

- `organizations 1─* memberships *─1 users`; `roles 1─* role_permissions`; `role_assignments` → user \| team, scope org \| workspace.
- `knowledge_bases 1─* documents 1─* document_versions`; `documents 1─* chunks 1─1 chunk_embeddings`; `chunks.parent_id` for parent-child.
- `resource_grants (resource_type, resource_id, subject_type, subject_id, privilege, effect, expires_at)`.
- `conversations 1─* messages 1─* citations`; `conversation_shares`; `message_feedback`.
- `jobs`, `activity_events`, `audit_events` (append-only trigger), `usage_records`, `api_keys`.