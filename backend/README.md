# Enterprise Document Intelligence — Backend

FastAPI service for the **Enterprise Document Intelligence / Advanced RAG Assistant**:
multi-tenant, permission-aware RAG with traceable citations, on PostgreSQL 16 + pgvector.

## Quick Start (Docker)

```bash
cd ../
docker compose up -d --build
# API at http://localhost:8000
# Docs at http://localhost:8000/docs
```

## Local Development (No Docker)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev,local-embeddings]"
cp ../.env.example .env            # edit with your secrets
python scripts/dev.py              # embedded PostgreSQL + migrations + API on :8000
python scripts/seed_demo.py        # optional: seed demo org with sample docs
```

## Testing

```bash
pytest -q
pytest -m "not slow" -q            # skip slow tests
pytest -m "network" -q             # tests needing internet (LLM APIs)
```

## Project Structure

```
backend/
├── app/
│   ├── api/           # Routes, dependencies, middleware
│   ├── config/        # Pydantic settings (settings.py)
│   ├── db/            # SQLAlchemy engine, RLS session
│   ├── ingestion/     # Loaders, parsers, chunkers, pipeline
│   ├── llm/           # Provider abstraction (OpenAI, Anthropic, Groq, Ollama, local)
│   ├── models/        # SQLAlchemy models
│   ├── rag/           # Engine, retrieval, embeddings, grounding, index
│   ├── rbac/          # Permission catalogue, authorizer
│   ├── jobs/          # PostgreSQL job queue, worker, scheduler
│   └── utils/         # Logging, tokens, errors
├── alembic/           # Migrations: 0001_schema, 0002_rls
├── tests/             # 50+ tests against real PostgreSQL+pgvector
├── scripts/           # dev.py, seed_demo.py, bootstrap_admin.py
├── pyproject.toml
├── Dockerfile
└── README.md
```

## Key Scripts

| Script | Purpose |
|--------|---------|
| `scripts/dev.py` | Start API with embedded DB for local dev |
| `scripts/seed_demo.py` | Seed demo organization with sample documents |
| `scripts/bootstrap_admin.py` | Create bootstrap admin user |

## Documentation

- [Architecture](../docs/ARCHITECTURE.md)
- [API Reference](../docs/API.md)
- [Deployment](../DEPLOYMENT.md)
- [RAG Evaluation](../docs/RAG_EVALUATION.md)
- [Security](../SECURITY.md)