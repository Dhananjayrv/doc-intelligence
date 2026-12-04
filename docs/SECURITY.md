# Security

**Enterprise Document Intelligence / Advanced RAG Assistant**

---

## Security Model

### Multi-Tenancy with Row-Level Security (RLS)
- **Every tenant table** has RLS enabled and forced: `org_id = current_setting('app.current_org')`
- Application connects as **non-superuser, non-BYPASSRLS** role (`docintel_app`)
- API refuses to start in production if connected as superuser/BYPASSRLS
- Tenant context set per-transaction via `after_begin` hook: `SET LOCAL app.current_org = '...'`
- Defence in depth: all queries also filter by `org_id` explicitly

### Authorization (Two Layers)

#### 1. Capabilities (30+ permissions)
- Permissions granted via roles → users/teams at org/workspace scope
- Expiry support; deny-wins for conflicting grants
- Predefined roles: Owner, Admin, KB Manager, Developer, Analyst, Member, Read-Only
- Custom roles cannot exceed creator's permissions (escalation prevention)
- API keys capped to their scopes

#### 2. Resource Privileges
- `none < read < write < manage` on knowledge bases, documents, API keys
- Implicit rules (owner, `kb.access_all`, KB visibility `org`/`workspace`)
- Explicit grants to users, teams, departments, roles, workspaces
- **Deny grants beat every allow, including admin**
- Grants can expire

### Citation Re-Authorization
- Every conversation view, export, share, or preview re-checks authorization
- Citations from revoked documents are hidden
- Past answers don't leak unauthorized content

### Platform Admin Isolation
- Platform admins have **zero tenant content access**
- Support access requires time-boxed, read-only grant from org owner
- Every support request audited

---

## RAG-Specific Protections

### Prompt Injection Screening
- All uploaded content scanned for instruction-like patterns
- Suspicious chunks flagged (`injection_suspect` metadata)
- Flagged chunks excluded from retrieval by default
- Admin can review flagged content

### Grounding & Citation Verification
- Sources wrapped as untrusted data in prompt
- Instruction-like spans neutralised
- Model must cite `[S#]`; invented labels stripped and reported
- Each cited sentence checked for lexical support against source
- **Strict policy**: uncited model answer withheld → extractive fallback shown
- **Lenient policy**: answer shown with warning if ungrounded
- **Extractive policy**: no model call; quoted passages returned

### Honest Refusals
- Insufficient evidence (IDF-weighted coverage + calibrated dense similarity) → refusal
- No model call made for low-evidence questions
- Without configured model → extractive answer (clearly labelled)

---

## Data Protection

### Encryption at Rest
- **Database credentials**: Fernet-encrypted in DB (rotatable keys via `ENCRYPTION_KEYS`)
- **Object storage**: MinIO/S3 with SSE (server-side encryption)
- **Backups**: Encrypted before storage (GPG/age)

### Encryption in Transit
- **Production**: Caddy (Let's Encrypt TLS 1.3) on all external traffic
- **Internal**: mTLS recommended for multi-node deployments
- **Database**: TLS required (`sslmode=verify-full` in production)

### Secrets Management
- **Never** commit `.env` — use `.env.example` template
- Runtime secrets injected via Docker secrets or env vars
- Rotation: `ENCRYPTION_KEYS` supports multiple keys (first encrypts, all decrypt)
- API keys: scoped, expirable, rate-limited, revocable

---

## Input Validation & Sanitization

### Uploads
- **Size limit**: `MAX_UPLOAD_MB` (default 100 MB)
- **Format validation**: Extension + magic bytes; rejected: `.exe`, `.sh`, `.bat`, `.jar`, `.php`, etc.
- **ZIP bomb protection**: Extraction limits (depth, ratio, total size)
- **Secrets scanning**: API keys, tokens, passwords detected and rejected
- **Injection screening**: All text content scanned for prompt injection patterns

### SSRF Protection
- `ALLOW_PRIVATE_NETWORK_TARGETS=false` by default for web ingestion
- `SSRF_ALLOWLIST` for approved internal hosts (e.g., internal Ollama)
- Database connectors: admin-selected tables/columns only; row filters applied
- SQLite: `SQLITE_ALLOWED_DIRS` restricts file access

### Rate Limiting
| Endpoint | Limit |
|----------|-------|
| Login | 10/min per IP |
| Register | 10/hour per IP |
| API | 600/min per key/user |
| Ingestion | `MAX_BATCH_FILES` per request |

---

## Authentication & Session Security

### Tokens
- **Access token**: JWT (HS256), 15 min TTL, in memory only
- **Refresh token**: Opaque, 14 day TTL, httpOnly SameSite=Strict cookie
- **Rotation**: Refresh token rotated on each use; old token invalidated
- **Revocation**: Token blocklist on logout, password change, deactivation

### Passwords
- Argon2id (via `argon2-cffi`), configurable min length (default 10)
- Breach check via HaveIBeenPwned API (optional)
- MFA: TOTP (RFC 6238), optional per user, required for admins

### API Keys
- Prefix `rk_` (org-scoped) / `pk_` (personal)
- Scoped permissions (subset of user's permissions)
- Expiry, rate limits, IP allowlist optional
- HMAC-SHA256 signature for webhook verification

---

## Audit & Compliance

### Append-Only Audit Log
- Table: `audit_events` (triggered on all mutating operations)
- Fields: `org_id`, `user_id`, `action`, `resource_type`, `resource_id`, `before`, `after`, `timestamp`, `ip`, `request_id`
- **Immutable**: trigger prevents UPDATE/DELETE
- Platform admins: read-only, cannot delete

### Usage Records
- Table: `usage_records` (chat, retrieval, ingestion, embeddings)
- Fields: `org_id`, `user_id`, `api_key_id`, `kind`, `provider`, `model`, `tokens_in`, `tokens_out`, `cost_usd`, `latency_ms`
- Used for billing, analytics, quota enforcement

### Webhook Signatures
- HMAC-SHA256 over `<timestamp>.<raw body>`
- Header: `X-RAG-Signature: sha256=<hex>`
- Verification example in [API.md](API.md#webhooks)

---

## Secure Development

### Code Quality
- `ruff` (lint, import sort), `mypy` (strict), `pytest` (100% critical paths)
- Pre-commit hooks: `ruff check`, `mypy`, `pytest -x -q`
- CI: lint → typecheck → test → build → security scan

### Dependency Scanning
```bash
# Weekly
pip-audit -r requirements.txt
npm audit
```

### Container Security
- Non-root user in Dockerfile (`UID 1000`)
- Read-only root filesystem where possible
- Dropped capabilities: `ALL` dropped, only `NET_BIND_SERVICE` if needed
- No secrets in images (`.dockerignore` includes `.env`, `.venv`)

---

## Incident Response

### Breach Notification
1. Detect (audit log alert, usage anomaly, external report)
2. Contain (revoke tokens, disable API keys, restrict network)
3. Assess (audit log export, usage record analysis)
4. Notify (affected orgs, platform admin, authorities if required)
5. Remediate (rotate secrets, patch, deploy)
6. Post-mortem (public if customer data affected)

### Key Contacts
- Security: security@docintel.example.com
- Platform Admin: admin@docintel.example.com

---

## Known Limitations & Mitigations

| Limitation | Mitigation |
|------------|------------|
| RLS bypass via superuser | API refuses to start as superuser; DB role locked down |
| Prompt injection in user questions | Injection screening on all text input; model instructed to ignore instructions in context |
| Citation hallucination | Citation verification strips invented labels; strict policy withholds uncited answers |
| Cross-tenant leakage via shared embeddings | Each KB has independent embedding space; dimension mismatches rejected |
| Model provider data retention | Use local models (Ollama) or providers with zero-retention contracts |
| Audit log tampering | Append-only trigger; platform admins read-only |

---

## Reporting Security Issues

**Email**: security@dhananjayrv.example.com  
**PGP Key**: [link]  
**Scope**: Vulnerabilities in code, infrastructure, or deployment  
**Response**: Acknowledgment within 48h; fix timeline based on severity