# Enterprise Document Intelligence / Advanced RAG Assistant

**Enterprise-grade document ingestion, retrieval, and answer-generation system with traceable citations.**

Built by **Dhananjay Kumar Singh** — Full-Stack AI Engineer · AWS · DevOps · ML/AI

---

## Overview

A production-ready RAG (Retrieval-Augmented Generation) platform that lets organizations:

- **Ingest** documents (PDF, DOCX, TXT, MD, HTML, CSV, XLSX, JSON) with OCR-ready design
- **Search** via hybrid retrieval (dense vector + BM25 sparse) with RRF fusion
- **Answer** questions grounded in retrieved sources with page/section citations
- **Control access** with multi-tenant isolation, RBAC, and permission-aware retrieval
- **Evaluate** retrieval quality and answer faithfulness with automated metrics

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           Enterprise Document Intelligence                   │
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

## Key Features

| Feature | Description |
|---------|-------------|
| **Multi-format Ingestion** | PDF (PyMuPDF), DOCX, TXT, MD, HTML, CSV, XLSX, JSON |
| **Smart Chunking** | Recursive, semantic, markdown-aware, code-aware, table-aware |
| **Hybrid Retrieval** | pgvector dense + PostgreSQL BM25 sparse with RRF fusion |
| **Reranking** | Feature-based (dense+BM25+coverage+proximity), Cohere, cross-encoder |
| **Citations** | Page, section, sheet row, chunk locators — clickable in UI |
| **Grounding** | Strict/lenient/extractive policies, citation verification, honest refusals |
| **Multi-tenancy** | PostgreSQL RLS on all tables, tenant-scoped sessions |
| **RBAC** | 30+ permissions, role grants with deny-wins, expiry, workspace scoping |
| **Observability** | Structured logs, OpenTelemetry, usage tracking, audit logs |
| **Evaluation** | Golden QA sets, retrieval metrics (Recall@k, MRR), faithfulness (LLM-as-judge) |

---

## Quick Start

### Prerequisites
- Docker & Docker Compose
- Git

### 1. Clone & Configure
```bash
git clone https://github.com/dhananjayrv/doc-intelligence.git
cd doc-intelligence
cp .env.example .env
# Edit .env with your secrets (JWT_SECRET, ENCRYPTION_KEYS, DB passwords, etc.)
```

### 2. Start Services
```bash
docker compose up -d --build
```

### 3. Access
- **Frontend**: http://localhost:3000
- **API Docs**: http://localhost:8000/docs
- **API Health**: http://localhost:8000/health

### 4. First Login
- Register a new account at `/auth/register`
- Or use bootstrap admin (if `BOOTSTRAP_ADMIN_EMAIL/PASSWORD` set in `.env`)

---

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/v1/index` | Index documents from a folder or uploaded files |
| `POST` | `/api/v1/ask` | Ask a question, get grounded answer with citations |
| `GET` | `/api/v1/documents` | List documents in knowledge base |
| `POST` | `/api/v1/documents/upload` | Upload and ingest a document |
| `DELETE` | `/api/v1/documents/{id}` | Delete a document |
| `GET` | `/api/v1/conversations` | List conversations |
| `GET` | `/api/v1/conversations/{id}` | Get conversation with messages |
| `POST` | `/api/v1/conversations` | Create new conversation |
| `GET` | `/health` | Health check |

---

## Development (No Docker)

### Backend
```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[dev,local-embeddings]"
cp ../.env.example .env
# Edit .env
python scripts/dev.py          # API at :8000
python scripts/seed_demo.py    # Optional demo data
```

### Frontend
```bash
cd frontend
npm install
npm run dev                    # UI at :3000
```

---

## Project Structure

```
doc-intelligence/
├── backend/                    # FastAPI application
│   ├── app/
│   │   ├── api/                # Routes, dependencies, middleware
│   │   ├── config.py           # Pydantic settings
│   │   ├── db/                 # SQLAlchemy, RLS session
│   │   ├── ingestion/          # Loaders, parsers, chunkers, pipeline
│   │   ├── llm/                # Provider abstraction (10+ providers)
│   │   ├── models/             # SQLAlchemy models (15 tables)
│   │   ├── rag/                # Engine, retrieval, embeddings, grounding
│   │   ├── rbac/               # Permission catalogue, authorizer
│   │   ├── jobs/               # PostgreSQL job queue
│   │   └── utils/              # Logging, tokens, errors
│   ├── alembic/                # Migrations: 0001_schema, 0002_rls
│   ├── tests/                  # 50+ tests against real PostgreSQL+pgvector
│   └── scripts/                # dev.py, seed_demo.py, bootstrap_admin.py
├── frontend/                   # Next.js 15 App Router
│   ├── src/
│   │   ├── app/                # Pages (chat, documents, admin, settings)
│   │   ├── components/         # Chat, Sources panel, Upload, Admin
│   │   ├── lib/                # API client, auth, state (TanStack Query)
│   │   └── hooks/              # Custom React hooks
│   └── package.json
├── deploy/                     # Deployment configs
│   ├── docker-compose.yml
│   ├── Caddyfile               # TLS termination
│   └── postgres/10-init.sh     # DB init (app role, extensions)
├── docs/                       # Documentation
│   ├── ARCHITECTURE.md
│   ├── API.md
│   ├── DEPLOYMENT.md
│   ├── RAG_EVALUATION.md
│   └── SECURITY.md
├── .github/workflows/ci.yml    # GitHub Actions CI
├── .env.example
├── LICENSE
└── README.md
```

---

## Configuration

Key environment variables (see `.env.example`):

| Category | Variables |
|----------|-----------|
| **Database** | `POSTGRES_SUPERUSER_PASSWORD`, `APP_DB_USER`, `APP_DB_PASSWORD`, `APP_DB_NAME` |
| **Storage** | `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `S3_BUCKET` |
| **Auth** | `JWT_SECRET`, `ENCRYPTION_KEYS`, `ACCESS_TOKEN_TTL_MINUTES` |
| **LLM Providers** | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GROQ_API_KEY`, `GOOGLE_API_KEY`, `OLLAMA_BASE_URL` |
| **Embeddings** | `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`, `EMBEDDING_DIM` |
| **RAG** | `RAG_CHUNK_SIZE`, `RAG_TOP_K`, `RAG_RERANK`, `RAG_GROUNDING_POLICY` |

---

## Evaluation

```bash
cd backend
python -m eval.run_eval --dataset golden_qa.jsonl --output results.json
```

Metrics computed:
- **Retrieval**: Recall@k, MRR, nDCG
- **Generation**: Faithfulness (LLM-as-judge), Citation precision, Answer relevance
- **End-to-end**: Groundedness, Refusal accuracy

---

## Deployment

See [DEPLOYMENT.md](DEPLOYMENT.md) for:
- Single-server Docker Compose (with Caddy TLS)
- Multi-server (separate DB, Redis, S3)
- AWS/GCP/Azure managed services
- Backup/restore procedures
- Upgrade process

---

## Security

- **Row-Level Security** on all tenant tables (PostgreSQL enforced)
- **RBAC** with deny-wins, role grants with expiry, workspace scoping
- **Citation re-authorization** on every conversation view/export
- **Platform admins have zero tenant content access**
- **Injection screening** on all uploaded content
- **Encrypted credentials** (Fernet) for database connections

See [SECURITY.md](SECURITY.md) for details.

---

## Author

**Dhananjay Kumar Singh**  
Full-Stack AI Engineer · AWS · DevOps · ML/AI  
GitHub: [@dhananjayrv](https://github.com/dhananjayrv)  
LinkedIn: [linkedin.com/in/dhananjay-kumar-singh-1b2688236](https://linkedin.com/in/dhananjay-kumar-singh-1b2688236)  
Email: kdhananjay444@gmail.com

---

**Enterprise Document Intelligence** is built for production use — designed to handle real-world document workloads with enterprise-grade security, multi-tenant isolation, and audit-grade traceability.