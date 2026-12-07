# Architecture

Enterprise RAG & Knowledge Intelligence Platform. A multi-tenant, permission-aware retrieval-augmented generation platform: organizations centralize documents, datasets, databases and web/code sources, and ask questions answered with verifiable citations — only from content each user may access.

---

## System Overview

```mermaid
graph TB
    subgraph Client["🌐 Client Layer"]
        Browser["🖥️ Browser\nNext.js 15 · TanStack Query · React Flow"]
        Token["🔐 Auth Tokens\nAccess: memory · Refresh: httpOnly cookie"]
    end

    subgraph Edge["🛡️ Edge Layer"]
        Caddy["🔒 Caddy\nHTTPS · TLS Termination"]
        SSE["📡 SSE\nEvents · Chat Streaming"]
    end

    subgraph API["⚙️ API Layer (FastAPI)"]
        Auth["🔑 Auth"]
        Orgs["🏢 Orgs"]
        Structure["📁 Structure"]
        Roles["👥 Roles/Grants"]
        Knowledge["📚 Knowledge"]
        Chat["💬 Chat"]
        Databases["🗄️ Databases/Datasets"]
        Integrations["🔌 Integrations"]
        Graph["🕸️ Connections Graph/Events"]
        AIProviders["🤖 AI Providers/Agents"]
        Analytics["📊 Analytics"]
        APIKeys["🔐 API Keys"]
        Webhooks["🔔 Webhooks"]
        Admin["👑 Admin"]
    end

    subgraph Services["⚙️ Core Services"]
        RBAC["🛡️ RBAC Authorizer"]
        Ingestion["📥 Ingestion"]
        RAG["🔍 RAG Engine"]
        Text2SQL["📊 Text-to-SQL"]
        Connectors["🔌 Connectors"]
        Billing["💰 Billing Limits"]
        Audit["📋 Audit/Activity"]
        Storage["💾 Storage"]
    end

    subgraph Data["💾 Data Layer"]
        Postgres[("PostgreSQL 16 + pgvector\nRLS on 42 tables")]
        JobWorker["⚙️ Job Worker\n(Same Code)\nSKIP LOCKED · Retries · DLQ"]
        Redis[("Redis\nEvents · Rate Limit\n(Optional)")]
        MinIO[("MinIO / S3\nOriginals · Datasets")]
    end

    subgraph External["🌐 External"]
        LLM["LLM Providers"]
        Embeddings["Embedding APIs"]
        CustomerDB["Customer Databases"]
        Web["Web / GitHub / S3"]
    end

    Browser --> Caddy
    Browser --> SSE
    Token --> Caddy
    Caddy --> API
    SSE --> API

    API --> Services
    API --> Data

    Services --> Data
    Services --> External

    Data -.-> External

    classDef client fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#f8fafc;
    classDef edge fill:#0f172a,stroke:#f97316,stroke-width:2px,color:#f8fafc;
    classDef api fill:#0f172a,stroke:#22c55e,stroke-width:2px,color:#f8fafc;
    classDef services fill:#0f172a,stroke:#a855f7,stroke-width:2px,color:#f8fafc;
    classDef data fill:#0f172a,stroke:#eab308,stroke-width:2px,color:#f8fafc;
    classDef external fill:#0f172a,stroke:#ec4899,stroke-width:2px,color:#f8fafc;

    class Browser,Token client;
    class Caddy,SSE edge;
    class Auth,Orgs,Structure,Roles,Knowledge,Chat,Databases,Integrations,Graph,AIProviders,Analytics,APIKeys,Webhooks,Admin api;
    class RBAC,Ingestion,RAG,Text2SQL,Connectors,Billing,Audit,Storage services;
    class Postgres,JobWorker,Redis,MinIO data;
    class LLM,Embeddings,CustomerDB,Web external;
```

---

## Repository Layout

| Path | Contents |
| --- | --- |
| `backend/app/config` | `pydantic-settings` configuration (kept from CSV-AI, extended) |
| `backend/app/db` | Declarative base, mixins, engine/session with tenant binding |
| `backend/app/models` | 47 tables: tenancy, RBAC, knowledge, connections/jobs/events, chat, AI, platform |
| `backend/app/rbac` | Permission catalogue + 11 predefined roles; the authorization engine |
| `backend/app/api` | Dependencies (principal, org context), middleware, v1 routers |
| `backend/app/ingestion` | Type detection & validation, 30+ format parsers, normalisation, pipeline job |
| `backend/app/rag` | Chunking, embeddings, pgvector/BM25 index, retrieval pipeline, grounding, answer engine |
| `backend/app/text2sql` | SQL validator/rewriter (sqlglot) and NL→SQL engine |
| `backend/app/connectors` | Database connectors (SQLAlchemy, MongoDB) and integrations (web, sitemap, RSS, GitHub, S3) |
| `backend/app/llm` | Provider abstraction from CSV-AI, extended to 10 provider kinds; DB-driven registry |
| `backend/app/data`, `app/analysis` | CSV-AI's loader/profiler/sampler and Chat/Summary/Analysis services (retained) |
| `backend/app/jobs` | PostgreSQL job queue, worker, scheduler, maintenance jobs |
| `backend/app/events` | Organisation-scoped pub/sub (memory or Redis) |
| `backend/app/agents` | Tool-using agent runtime |
| `backend/alembic` | Migrations: `0001` schema, `0002` RLS policies, audit trigger, vector indexes, plans |
| `backend/tests` | 164 tests against real PostgreSQL + pgvector (embedded) |
| `backend/eval` | RAG evaluation harness and results |
| `frontend/src` | Next.js app: design system, shell, 17 sections, chat, Connections command center |
| `deploy/` | Postgres init (app role), Caddyfile, backup/restore |

---

## Multi-tenancy

```mermaid
graph LR
    subgraph Tenant["🏢 Multi-Tenant Architecture"]
        OrgID["org_id on Every Row"]
        RLS["Row-Level Security\n42 Tables Enabled"]
        Policy["Policy: org_id = current_setting('app.current_org')"]
        SystemBypass["System Bypass Flag\nWorkers/Platform Jobs"]
        Membership["Membership-Aware Policies\norganizations · memberships"]
    end

    subgraph Enforcement["🔒 Enforcement"]
        NonSuperuser["Non-Superuser Role\nrag_app (non-BYPASSRLS)"]
        SessionHook["SQLAlchemy after_begin Hook\nset_config(..., is_local=true)"]
        ExplicitFilter["Explicit org_id Filter\nDefence in Depth"]
        AuditEvents["Platform Audit Events\norg_id IS NULL"]
    end

    OrgID --> RLS
    RLS --> Policy
    Policy --> SystemBypass
    Policy --> Membership

    NonSuperuser --> SessionHook
    SessionHook --> ExplicitFilter
    ExplicitFilter --> AuditEvents

    classDef tenant fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#f8fafc;
    classDef enforcement fill:#0f172a,stroke:#ef4444,stroke-width:2px,color:#f8fafc;

    class OrgID,RLS,Policy,SystemBypass,Membership tenant;
    class NonSuperuser,SessionHook,ExplicitFilter,AuditEvents enforcement;
```

### Key Principles

1. **Every tenant row carries `org_id`** — 42 tables have Row-Level Security enabled and forced with the policy `org_id = current_setting('app.current_org')` (plus a system-bypass flag used only by workers/platform jobs). `organizations` and `memberships` have membership-aware policies.

2. **Transaction-scoped context** — Each transaction publishes its tenant context through `set_config(..., is_local => true)` in a SQLAlchemy `after_begin` hook, so the context is re-applied after every commit and can never leak to a pooled connection.

3. **Non-superuser enforcement** — The application must connect as a **non-superuser, non-BYPASSRLS** role (`rag_app`); the API refuses to start in production otherwise, and a test asserts it.

4. **Defence in depth** — Services also filter by `org_id` explicitly. Tests prove that a query with *no* org filter still returns only the bound tenant's rows and that cross-tenant writes are rejected by PostgreSQL.

5. **Platform audit** — Platform-level audit events (`org_id IS NULL`) are write-only from request contexts.

---

## Authorization Model

```mermaid
graph TB
    subgraph Capabilities["🎯 Capabilities Layer"]
        Perms["55 Capabilities\nkb.upload, db.query, admin.audit, …"]
        Roles["11 Predefined Roles\nOwner, Admin, Security Admin,\nWorkspace Admin, KB Manager,\nData Source Manager, Developer,\nAnalyst, Standard, Read-Only"]
        Assignments["Role Assignments\nUser | Team → Scope: Org | Workspace"]
        Custom["Custom Roles\nEscalation Prevention"]
        APIKeys["API Keys\nScoped to Capabilities"]
    end

    subgraph Resources["📦 Resource Privileges Layer"]
        Types["Resource Types\nKB, Document, DB Connection, Agent"]
        Levels["Privilege Levels\nnone < read < write < manage"]
        Implicit["Implicit Rules\nOwner, kb.access_all,\nKB Visibility: org/workspace"]
        Explicit["Explicit Grants\nUser, Team, Dept, Role,\nWorkspace, Organization"]
        Deny["Deny Grants\nCap privilege, beats ALL allow\nIncluding Admin"]
        Expiry["Expiry\nTime-Boxed Grants"]
        Restricted["Restricted ACL Mode\nDocument-Level Grants"]
        DBGrants["Database Grants\nTable-Level Narrowing"]
    end

    subgraph Runtime["⚡ Runtime"]
        Scope["Authorizer.access_scope()\nPer-Request Computation"]
        Compiled["Compiled into SQL\nUnauthorized chunks never fetched"]
        Reauth["Citation Re-authorization\nOn View/Preview/Share/Export"]
        Platform["Platform Admin\nZero Tenant Content Access"]
        Support["Support Window\nTime-Boxed, Read-Only, Audited"]
    end

    Capabilities --> Resources
    Resources --> Runtime

    classDef caps fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#f8fafc;
    classDef resources fill:#0f172a,stroke:#22c55e,stroke-width:2px,color:#f8fafc;
    classDef runtime fill:#0f172a,stroke:#f97316,stroke-width:2px,color:#f8fafc;

    class Perms,Roles,Assignments,Custom,APIKeys caps;
    class Types,Levels,Implicit,Explicit,Deny,Expiry,Restricted,DBGrants resources;
    class Scope,Compiled,Reauth,Platform,Support runtime;
```

### Two Layers, Both Enforced Server-Side

1. **Capabilities** (55 total) — come from roles assigned to a user directly or via a team, at organisation or workspace scope, with optional expiry. Predefined roles: Owner, Admin, Security Administrator, Workspace Admin, Knowledge Base Manager, Data Source Manager, Developer, Analyst, Standard Member, Read-Only User; custom roles cannot exceed the creator's permissions or rank (escalation prevention). API keys are capped to their scopes.

2. **Resource Privileges** (`none < read < write < manage`) — on knowledge bases, documents, database connections and agents: implicit rules (owner, `kb.access_all`, KB visibility `org`/`workspace`) combined with explicit grants to users, teams, departments, roles, workspaces or the whole organisation. **Deny grants cap the privilege and beat every allow, including admin access.** Grants can expire. Documents in `restricted` ACL mode additionally require a document grant. Database grants can be narrowed to specific tables.

`Authorizer.access_scope()` computes, once per request, the readable knowledge bases plus denied and restricted-allowed documents. That scope is compiled into the SQL of every retrieval query, so unauthorized chunks are never fetched, scored, cited, cached or exported. Past citations are re-authorized whenever a conversation is viewed, previewed, shared or exported.

Platform administrators have **no** tenant content access. An organisation owner can grant a time-boxed, read-only support window; every request made under it is audited.

---

## Ingestion Pipeline

```mermaid
flowchart TD
    Upload["📤 Upload"]
    Spool["🧵 Spool\nSize Limit · SHA-256"]
    Detect["🔍 Detect\nExtension + Magic Bytes\nSecrets/Executables Rejected\nZip-Bomb Checks"]
    Store["💾 Store\nObject Key per Tenant"]
    DocVersion["📄 Document + DocumentVersion"]
    Job["⚙️ Job Enqueue"]

    IngestJob["⚙️ ingest_document Job"]
    Parse["📝 Parse"]
    Normalize["🔧 Normalize\nNFKC · Control/Bidi Chars · Whitespace"]
    LangDetect["🌐 Language Detection"]
    AutoTags["🏷️ Auto-Tags"]
    Injection["🛡️ Prompt-Injection Screening"]
    Chunk["✂️ Chunk"]
    Embed["🧮 Embed\nBatches + Progress Events"]
    Replace["🔄 Atomically Replace\nChunks/Embeddings"]
    Datasets["📊 Derive Datasets\nParquet + Profile"]
    Events["📢 Emit Events\ndocument.ingested · index.updated · pipeline.completed"]

    Upload --> Spool --> Detect --> Store --> DocVersion --> Job
    Job --> IngestJob
    IngestJob --> Parse --> Normalize --> LangDetect --> AutoTags --> Injection --> Chunk --> Embed --> Replace --> Datasets --> Events

    Duplicate["🔁 Duplicate Detection\nSame Hash in KB"]
    ReplaceDoc["🔄 replace_document_id\nNew Version + Incremental Re-index"]

    Duplicate -.-> ReplaceDoc
    ReplaceDoc -.-> IngestJob

    classDef start fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#f8fafc;
    classDef process fill:#0f172a,stroke:#f97316,stroke-width:2px,color:#f8fafc;
    classDef events fill:#0f172a,stroke:#22c55e,stroke-width:2px,color:#f8fafc;
    classDef duplicate fill:#0f172a,stroke:#a855f7,stroke-width:2px,color:#f8fafc;

    class Upload,Spool,Detect,Store,DocVersion,Job start;
    class Parse,Normalize,LangDetect,AutoTags,Injection,Chunk,Embed,Replace,Datasets process;
    class Events events;
    class Duplicate,ReplaceDoc duplicate;
```

### Pipeline Stages

1. **Upload → Spool** — Size limit, SHA-256 hash
2. **Detect** — Extension + magic bytes, secrets/executables rejected, zip-bomb checks
3. **Store** — Object key per tenant
3. **Document + DocumentVersion** — Version tracking
4. **Job Enqueue** — `ingest_document` job

### Job Execution

`parse → normalise (NFKC, control/bidi characters, whitespace) → language detection → auto-tags → prompt-injection screening → chunk → embed in batches with progress events → atomically replace the document's chunks/embeddings → derive datasets (Parquet + profile) for tabular files → emit `document.ingested`, `index.updated`, `pipeline.completed`.

### Citation Locators

Parsers keep citation locators: PDF page, heading trail, Excel sheet + row range, slide, code line range, notebook cell, EPUB chapter, source URL.

### Duplicate Handling

Duplicate uploads (same hash in a KB) are detected; re-uploading with `replace_document_id` creates a new version and re-indexes incrementally.

---

## RAG Engine

```mermaid
graph TB
    subgraph Components["🔧 RAG Components"]
        Chunking["✂️ Chunking\nStructure · Markdown · Fixed\nRecursive · Token · Sentence\nSemantic · Table-Aware · Parent-Child"]
        Embeddings["🧮 Embeddings\nHashing Baseline · OpenAI/Azure\nCohere · Voyage · HF/TEI\nOllama · ONNX/fastembed · Custom HTTP"]
        Index["📇 Index"]
        Retrieval["🔍 Retrieval"]
        Reranking["🏆 Reranking"]
        Context["📦 Context Assembly"]
        Generation["🤖 Generation"]
        Verification["✅ Citation Verification"]
        Evaluation["📊 Evaluation"]
    end

    subgraph Vector["📐 Vector Storage"]
        Vectors["chunk_embeddings(embedding vector)\nNo Fixed Dimension"]
        HNSW["Per-Dimension HNSW\n(embedding::vector(768)) WHERE dim = 768"]
        Dimension["Dimension Mismatches Rejected"]
    end

    subgraph Sparse["🔤 Sparse Retrieval"]
        BM25["Real Okapi BM25\nPostgreSQL Full-Text (GIN)\nPrefix Matching for Morphology"]
        Stats["Exact Stats Over\nAuthorized Scope"]
    end

    subgraph Hybrid["⚖️ Hybrid Fusion"]
        RRF["Reciprocal-Rank Fusion\n(Default)"]
        Weighted["Weighted Fusion"]
        FeatureRerank["Feature Reranker\nDense · Norm BM25 · IDF Coverage · Proximity"]
        Cohere["Cohere / Cross-Encoder"]
        MMR["MMR Diversification"]
        PRF["Pseudo-Relevance Feedback\nQuery Expansion (Offline)"]
        MultiQuery["LLM Multi-Query"]
        ParentChild["Parent-Child Expansion"]
        Compression["Contextual Compression"]
    end

    subgraph Advanced["🚀 Advanced RAG"]
        Conversational["Conversational RAG\nFollow-ups → Standalone Queries"]
        Structured["Structured Retrieval\nText-to-SQL for Analytics"]
        Grounding["Grounding\nSources as Untrusted Data\nInstruction Neutralization\nCitation [S#] Required\nInvented Labels Stripped\nLexical Support Check\nHonest Refusal\nExtractive Fallback"]
    end

    Chunking --> Index
    Embeddings --> Index
    Index --> Retrieval
    Retrieval --> Reranking
    Reranking --> Context
    Context --> Generation
    Generation --> Verification
    Verification --> Evaluation

    Index --> Vector
    Retrieval --> Sparse
    Retrieval --> Hybrid
    Hybrid --> Advanced

    classDef components fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#f8fafc;
    classDef vector fill:#0f172a,stroke:#22c55e,stroke-width:2px,color:#f8fafc;
    classDef sparse fill:#0f172a,stroke:#f97316,stroke-width:2px,color:#f8fafc;
    classDef hybrid fill:#0f172a,stroke:#a855f7,stroke-width:2px,color:#f8fafc;
    classDef advanced fill:#0f172a,stroke:#ec4899,stroke-width:2px,color:#f8fafc;

    class Chunking,Embeddings,Index,Retrieval,Reranking,Context,Generation,Verification,Evaluation components;
    class Vectors,HNSW,Dimension vector;
    class BM25,Stats sparse;
    class RRF,Weighted,FeatureRerank,Cohere,MMR,PRF,MultiQuery,ParentChild,Compression hybrid;
    class Conversational,Structured,Grounding advanced;
```

---

## Text-to-SQL

```mermaid
flowchart TD
    Gen["🤖 LLM Generation\n(1 Self-Correction Round)"]
    Validator["✅ Validator"]
    ReadOnly["📖 Single Read-Only Statement"]
    NoDDL["🚫 No DDL/DML/Session/Admin Nodes"]
    Dangerous["🚫 Dangerous Functions Blocked\npg_sleep · File Readers · set_config"]
    AllowList["✅ Table/Column Allow-Lists\nAdmin Selection ∩ User Grants"]
    Expand["🔍 SELECT * → Allowed Columns"]
    RowFilters["🛡️ Admin Row Filters\nFiltered Subqueries"]
    HardLimit["🔢 Hard LIMIT"]
    JoinLimits["🔗 Join Limits"]

    Approval["⏳ Approval Queue\nSensitive Tables · Cross Joins\nExecuted with Requester's Permissions\nNever Self-Approved"]

    Execution["⚡ Execution"]
    LiveDB["🗄️ Live DB\nRead-Only Transaction\nServer-Side Timeout"]
    DuckDB["🦆 DuckDB Sandbox\nIn-Memory · External Access Disabled\nConfig Locked"]

    Explanation["📝 Explanation + Chart Suggestion"]
    Logs["📋 sql_query_logs"]

    Gen --> Validator
    Validator --> ReadOnly --> NoDDL --> Dangerous --> AllowList --> Expand --> RowFilters --> HardLimit --> JoinLimits
    Validator --> Approval
    Approval --> Execution
    Execution --> LiveDB
    Execution --> DuckDB
    Execution --> Explanation --> Logs

    classDef gen fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#f8fafc;
    classDef validate fill:#0f172a,stroke:#ef4444,stroke-width:2px,color:#f8fafc;
    classDef exec fill:#0f172a,stroke:#22c55e,stroke-width:2px,color:#f8fafc;
    classDef output fill:#0f172a,stroke:#eab308,stroke-width:2px,color:#f8fafc;

    class Gen gen;
    class Validator,ReadOnly,NoDDL,Dangerous,AllowList,Expand,RowFilters,HardLimit,JoinLimits validate;
    class Approval,Execution,LiveDB,DuckDB exec;
    class Explanation,Logs output;
```

---

## Background Processing

```mermaid
graph TB
    subgraph Queue["📋 PostgreSQL-Backed Queue"]
        Enqueue["📨 Transactional Enqueue\nWith Data It Processes"]
        Claim["🔒 FOR UPDATE SKIP LOCKED"]
        Notify["🔔 NOTIFY rag_jobs"]
        TenantSession["🏢 Tenant Sessions\nRLS Stays On"]
        Retry["🔁 Exponential Backoff + Jitter"]
        DLQ["📬 Dead Letter\nAfter max_attempts + Notification"]
        Recover["♻️ Stale Lease Recovery"]
        Idempotency["🔑 Idempotency Keys\nPrevent Duplicate Work"]
        Scheduler["⏰ Scheduler\nAdvisory Lock · One Per Cluster\nScheduled Syncs"]
        Embedded["📦 JOB_BACKEND=embedded\nWorker Inside API"]
    end

    classDef queue fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#f8fafc;

    class Enqueue,Claim,Notify,TenantSession,Retry,DLQ,Recover,Idempotency,Scheduler,Embedded queue;
```

### Why PostgreSQL Queue Over Celery+Redis

- **Transactional enqueue** with the data it processes
- **One less service** to operate
- Workers claim jobs with `FOR UPDATE SKIP LOCKED`
- Wake on `NOTIFY rag_jobs`
- Run handlers inside **tenant sessions** (RLS stays on)
- Retry with exponential backoff + jitter
- Dead-letter after `max_attempts` with notification
- Recover stale leases
- Idempotency keys prevent duplicate work
- Scheduler (guarded by advisory lock, one per cluster) enqueues scheduled syncs
- `JOB_BACKEND=embedded` runs the worker inside the API for single-node installs

---

## Real-Time Events & Connections Command Center

```mermaid
graph LR
    subgraph Events["📡 Event System"]
        Activity["activity_events\nSource of Truth"]
        MemoryBus["In-Memory Bus"]
        RedisPubSub["Redis Pub/Sub"]
        SSE["/events/stream\nSSE Endpoint\nResumable: Last-Event-ID\nFiltered by Permission"]
    end

    subgraph Graph["🕸️ Connections Graph"]
        GraphAPI["/connections/graph\nEcosystem Graph\nVisibility-Filtered"]
        Nodes["Nodes\nOrg → Workspaces → KBs\nSources → Ingestion → KBs\nEmbedding Models → pgvector\nRAG Engine → AI Models → Agents\nLive DBs → RAG Engine"]
        Edges["Animated Edges\nParticles = Real States\nReduced-Motion Support"]
        Frontend["React Flow\nCustom Nodes\nGrouping for Large Graphs"]
    end

    Activity --> MemoryBus
    Activity --> RedisPubSub
    MemoryBus --> SSE
    RedisPubSub --> SSE

    Activity --> GraphAPI
    GraphAPI --> Nodes
    Nodes --> Edges
    Edges --> Frontend

    classDef events fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#f8fafc;
    classDef graph fill:#0f172a,stroke:#a855f7,stroke-width:2px,color:#f8fafc;

    class Activity,MemoryBus,RedisPubSub,SSE events;
    class GraphAPI,Nodes,Edges,Frontend graph;
```

---

## Frontend Architecture

```mermaid
graph TB
    subgraph Stack["🛠️ Tech Stack"]
        NextJS["Next.js App Router"]
        TS["TypeScript Strict"]
        Tailwind["Tailwind + CSS Variables\nLight/Dark Design Tokens"]
        Radix["Radix Primitives"]
        TanStack["TanStack Query"]
    end

    subgraph Auth["🔐 Authentication"]
        AccessToken["Access Token: In Memory"]
        RefreshToken["Refresh Token: httpOnly Cookie\nSameSite=Strict → /api/v1/auth"]
        CustomHeader["Custom Header for Refresh\nCSRF Guard"]
    end

    subgraph Navigation["🧭 Navigation"]
        Permissions["Derived from Effective Permissions"]
        Rechecked["Every Action Re-checked by API"]
    end

    classDef stack fill:#0f172a,stroke:#38bdf8,stroke-width:2px,color:#f8fafc;
    classDef auth fill:#0f172a,stroke:#ef4444,stroke-width:2px,color:#f8fafc;
    classDef nav fill:#0f172a,stroke:#22c55e,stroke-width:2px,color:#f8fafc;

    class NextJS,TS,Tailwind,Radix,TanStack stack;
    class AccessToken,RefreshToken,CustomHeader auth;
    class Permissions,Rechecked nav;
```

---

## Key Data Relationships

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ MEMBERSHIPS : has
    MEMBERSHIPS }o--|| USERS : belongs_to
    ROLES ||--o{ ROLE_PERMISSIONS : has
    ROLE_ASSIGNMENTS }o--|| USERS : assigns
    ROLE_ASSIGNMENTS }o--|| TEAMS : assigns
    ROLE_ASSIGNMENTS }o--|| WORKSPACES : scopes
    KNOWLEDGE_BASES ||--o{ DOCUMENTS : contains
    DOCUMENTS ||--o{ DOCUMENT_VERSIONS : versions
    DOCUMENTS ||--o{ CHUNKS : chunks
    CHUNKS ||--|| CHUNK_EMBEDDINGS : vector
    CHUNKS }o--|| CHUNKS : parent_child
    DOCUMENTS ||--|| DATASETS : tabular
    RESOURCE_GRANTS }|--|| KNOWLEDGE_BASES : grants
    RESOURCE_GRANTS }|--|| DOCUMENTS : grants
    RESOURCE_GRANTS }|--|| DATABASE_CONNECTIONS : grants
    RESOURCE_GRANTS }|--|| AGENTS : grants
    DATABASE_CONNECTIONS ||--|| CREDENTIALS : encrypted
    DATABASE_CONNECTIONS ||--o{ SYNC_RUNS : runs
    DATABASE_CONNECTIONS ||--o{ HEALTH_CHECKS : checks
    DATABASE_CONNECTIONS }|--|| KNOWLEDGE_BASES : targets
    CONVERSATIONS ||--o{ MESSAGES : messages
    MESSAGES ||--o{ CITATIONS : cites
    CONVERSATIONS ||--o{ CONVERSATION_SHARES : shares
    MESSAGES ||--o{ MESSAGE_FEEDBACK : feedback
    JOBS ||--o{ ACTIVITY_EVENTS : produces
    AUDIT_EVENTS ||--|| TRIGGER : append_only
    USAGE_RECORDS }|--|| ORGANIZATIONS : tracks
    SQL_QUERY_LOGS }|--|| CONVERSATIONS : logs
    APPROVALS }|--|| SQL_QUERY_LOGS : approves
    WEBHOOKS ||--o{ WEBHOOK_DELIVERIES : delivers
    PLANS ||--o{ SUBSCRIPTIONS : manages
    API_KEYS }|--|| USERS : owns
    SUPPORT_ACCESS_GRANTS }|--|| ORGANIZATIONS : grants
```

---

## Summary

| Layer | Technology | Key Feature |
|-------|------------|-------------|
| **API** | FastAPI | Modular monolith, sync handlers |
| **Auth** | JWT + RBAC | 55 capabilities, 11 roles, deny-wins |
| **Database** | PostgreSQL 16 + pgvector | RLS on 42 tables, HNSW per dimension |
| **Queue** | PostgreSQL | Transactional, SKIP LOCKED, NOTIFY |
| **Cache** | Redis | Events, rate limit, optional |
| **Storage** | MinIO/S3 | Originals, datasets |
| **Frontend** | Next.js 15 | App Router, TanStack Query, React Flow |
| **Auth** | JWT + httpOnly Cookie | In-memory access, CSRF-guarded refresh |
| **Observability** | OpenTelemetry | Structured logs, tracing, audit |
| **CI/CD** | GitHub Actions | Lint, type-check, test, build, deploy |

The platform is designed for production use — handling real-world document workloads with enterprise-grade security, multi-tenant isolation, and audit-grade traceability.