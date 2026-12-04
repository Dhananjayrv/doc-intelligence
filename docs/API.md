# API Guide

The REST API is versioned under `/api/v1` and fully described by OpenAPI at `/api/v1/openapi.json` (interactive docs at `/docs` and `/redoc` on the API origin).

---

## Authentication

| Client | How |
|--------|-----|
| **Browser app** | `POST /auth/login` → access token (15 min) in the body, refresh token in an httpOnly cookie. Refresh with `POST /auth/refresh` and header `X-Requested-With: fetch`. |
| **Scripts / CLIs** | `POST /auth/login?transport=body` returns both tokens in the body; refresh with `POST /auth/refresh {"refresh_token": "…"}`. |
| **Integrations** | Create a scoped API key in **Settings → API Keys**; send `Authorization: Bearer rk_…`. Keys are bound to one organisation, carry only their scopes, expire, and are rate limited. |

**Organisation context**: User tokens must send `X-Org-Id: <organization id>` (list them with `GET /auth/me`). API keys are already bound to an organisation.

---

## Error Format

Every error uses one shape:

```json
{
  "error": {
    "code": "permission_denied",
    "message": "Missing permission: kb.upload",
    "request_id": "6f0c…",
    "details": {}
  }
}
```

| Code | HTTP | Description |
|------|------|-------------|
| `validation_error` | 422 | Request body/query params invalid |
| `authentication_required` | 401 | Missing or invalid token |
| `permission_denied` | 403 | Missing required permission |
| `not_found` | 404 | Resource not found |
| `conflict` | 409 | Resource already exists |
| `limit_exceeded` | 402 | Plan/resource limit reached |
| `rate_limited` | 429 | Too many requests |
| `unsafe_request` | 400 | SSRF/injection detected |
| `not_available` | 501 | Feature not enabled |
| `provider_error` | 502 | LLM/embedding provider error |
| `internal_error` | 500 | Unexpected server error |

Quote the `request_id` when reporting problems.

---

## Pagination

List endpoints return:

```json
{ "items": [...], "total": 100, "limit": 20, "offset": 0 }
```

Accept `limit` (max 100), `offset`, and endpoint-specific filters/sort.

---

## Endpoint Map

| Area | Endpoints |
|------|-----------|
| **Auth** | `/auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout[-all]`, `/auth/me`, `/auth/sessions`, `/auth/verify-email`, `/auth/password/{forgot,reset,change}`, `/auth/deactivate` |
| **Organisations** | `/orgs`, `/orgs/current`, `/orgs/current/settings`, `/members`, `/invitations`, `/invitations/{lookup,accept}`, `/support-access` |
| **Access Control** | `/permissions`, `/me/permissions`, `/roles`, `/role-assignments`, `/grants` |
| **Knowledge Bases** | `/knowledge-bases[/{id}]`, `/knowledge-bases/{id}/{documents,revisions,access}`, `/knowledge-bases/options` |
| **Documents** | `/documents[/{id}]`, `/documents/{id}/{chunks,versions,activity,download,reprocess}`, `/documents/bulk`, `/jobs[/{id}/{cancel,retry}]` |
| **Chat (RAG)** | `/chat/ask`, `/chat/stream`, `/conversations[/{id}]`, `/conversations/{id}/{shares,export}`, `/messages/{id}/feedback`, `/citations/{id}/preview` |
| **AI Providers** | `/ai/provider-kinds`, `/ai/providers[/{id}]`, `/ai/providers/{id}/{health,models}` |
| **Admin** | `/admin/{organizations,users,system,jobs,audit,plans}` |
| **Health** | `/health`, `/health/ready` |

---

## Common Workflows

```bash
API=https://localhost:8000/api/v1
KEY="Authorization: Bearer rk_xxxxxxxx.yyyyyyyy"
ORG=your-org-uuid

# Knowledge bases you can access
curl -s -H "$KEY" -H "X-Org-Id: $ORG" $API/knowledge-bases

# Upload documents (multipart, many files per request)
curl -s -H "$KEY" -H "X-Org-Id: $ORG" \
  -F files=@handbook.pdf -F files=@prices.xlsx \
  $API/knowledge-bases/$KB/documents

# Poll ingestion status
curl -s -H "$KEY" -H "X-Org-Id: $ORG" \
  "$API/documents?kb_id=$KB&status=processing"

# Ask (non-streaming) — answer, mode, confidence, citations with locators, timings
curl -s -H "$KEY" -H "X-Org-Id: $ORG" -H 'Content-Type: application/json' \
  -d '{"question":"Who approves expenses above 5,000 EUR?","kb_ids":["'$KB'"]}' \
  $API/chat/ask

# Ask (streaming, Server-Sent Events: meta, status, sources, token…, done)
curl -N -H "$KEY" -H "X-Org-Id: $ORG" -H 'Content-Type: application/json' \
  -d '{"question":"…"}' $API/chat/stream
```

---

## Chat Endpoints

### `POST /chat/ask` (Non-streaming)

**Request:**
```json
{
  "question": "How many remote days are allowed?",
  "kb_ids": ["kb-uuid-1"],
  "top_k": 6,
  "provider_id": "provider-uuid",
  "model": "claude-sonnet-5-5",
  "policy": "strict"
}
```

**Response:**
```json
{
  "answer": "Employees are allowed 3 remote days per week.",
  "mode": "llm",
  "confidence": 0.92,
  "grounded": true,
  "citations": [
    {
      "label": "S1",
      "ordinal": 1,
      "source_type": "document",
      "title": "Company Handbook",
      "filename": "handbook.md",
      "document_id": "doc-uuid",
      "kb_id": "kb-uuid",
      "chunk_id": "chunk-uuid",
      "locator": {"page": 1, "heading": "Remote Work Policy"},
      "locator_text": "Page 1 › Remote Work Policy",
      "snippet": "Acme Analytics allows employees to work remotely three days per week.",
      "score": 0.89,
      "cited": true
    }
  ],
  "follow_ups": ["What is the release process?", "What is the support SLA?"],
  "unsupported_sentences": [],
  "invalid_citations": [],
  "usage": {
    "prompt_tokens": 450,
    "completion_tokens": 85,
    "provider": "anthropic",
    "model": "claude-sonnet-5-5"
  },
  "timings": {
    "retrieval_ms": 42.3,
    "generation_ms": 1280.5,
    "total_ms": 1325.1
  }
}
```

### `POST /chat/stream` (Streaming SSE)

**Events:** `status` → `sources` → `token` (repeated) → `done` / `error`

```text
event: status
data: {"stage": "retrieving", "knowledge_bases": [{"id": "...", "name": "Company KB"}]}

event: sources
data: {"sources": [...], "retrieval_ms": 38.2, "trace": {...}}

event: token
data: {"text": "Employees"}

event: token
data: {"text": " are"}

...

event: done
data: {"message_id": "...", "content": "...", "mode": "llm", "confidence": 0.92, "grounded": true, "citations": [...], "follow_ups": [...], "usage": {...}, "timings": {...}}
```

---

## Document Upload

### `POST /knowledge-bases/{kb_id}/documents`

**Content-Type**: `multipart/form-data`

```bash
curl -s -H "$KEY" -H "X-Org-Id: $ORG" \
  -F files=@handbook.pdf \
  -F files=@prices.xlsx \
  $API/knowledge-bases/$KB/documents
```

**Response:**
```json
{
  "items": [
    {
      "id": "doc-uuid",
      "filename": "handbook.pdf",
      "status": "processing",
      "kb_id": "kb-uuid",
      "created_at": "2026-12-04T10:00:00Z"
    }
  ]
}
```

### `GET /documents?kb_id={kb_id}&status=processing`

Poll until `status` = `indexed` or `failed`.

---

## Health Checks

| Endpoint | Purpose |
|----------|---------|
| `GET /health` | Liveness probe (always 200 if process alive) |
| `GET /health/ready` | Readiness probe (DB, Redis, migrations OK) |

---

## Webhooks (Optional)

Subscribe to events: `document.*`, `index.updated`, `pipeline.completed`, `job.dead`.

Each delivery: `POST` with JSON `{id, type, data}` and headers:
- `X-RAG-Event`
- `X-RAG-Delivery`
- `X-RAG-Timestamp`
- `X-RAG-Signature: sha256=<hex>` (HMAC-SHA256 over `<timestamp>.<raw body>`)

```python
import hashlib, hmac

def verify(secret: str, timestamp: str, body: bytes, signature: str) -> bool:
    expected = "sha256=" + hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
```

Failed deliveries retry with exponential backoff; 4xx (except 408/429) are not retried.