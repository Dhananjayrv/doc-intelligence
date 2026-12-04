# Deployment Guide

**Enterprise Document Intelligence / Advanced RAG Assistant**

---

## Quick Start (Docker Compose)

### Prerequisites
- Docker Engine 24+ & Docker Compose v2+
- 4 GB+ RAM (8 GB recommended for local embeddings)
- Domain name with DNS A record pointing to server (for production TLS)

### 1. Clone & Configure
```bash
git clone https://github.com/dhananjayrv/doc-intelligence.git
cd doc-intelligence
cp .env.example .env
```

### 2. Generate Secrets
```bash
# JWT secret (32+ chars)
python -c "import secrets; print(secrets.token_urlsafe(48))"

# Fernet encryption keys (generate at least one)
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# Database passwords
openssl rand -base64 24
```

Edit `.env` and replace **every** `CHANGE_ME` value.

### 3. Start Services
```bash
docker compose up -d --build
```

### 4. Verify
```bash
docker compose ps                    # All services healthy?
curl http://localhost:8000/health    # API
curl http://localhost:3000           # Frontend
```

---

## Service Overview

| Service | Port | Purpose |
|---------|------|---------|
| **caddy** | 80/443 | TLS termination, reverse proxy |
| **web** | 3000 | Next.js frontend |
| **api** | 8000 | FastAPI backend |
| **worker** | — | Background job processor |
| **postgres** | 5432 | Primary DB + pgvector |
| **redis** | 6379 | Events, rate limits, job queue |
| **minio** | 9000/9001 | S3-compatible object storage |
| **migrate** | — | One-shot Alembic + admin bootstrap |

---

## Production Checklist

### Required Changes
- [ ] `ENVIRONMENT=prod`
- [ ] `DOMAIN=your.domain.com` (Caddy gets Let's Encrypt cert)
- [ ] `JWT_SECRET` = 48-char random
- [ ] `ENCRYPTION_KEYS` = at least one Fernet key
- [ ] `COOKIE_SECURE=true`
- [ ] `EMAIL_BACKEND=smtp` with real credentials
- [ ] Strong passwords for `POSTGRES_SUPERUSER_PASSWORD`, `APP_DB_PASSWORD`, `MINIO_ROOT_PASSWORD`
- [ ] Real LLM provider keys (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, etc.)
- [ ] `CORS_ORIGINS=https://your.domain.com`
- [ ] `PUBLIC_APP_URL=https://your.domain.com`

### Security
- [ ] Firewall: only 80/443 open to internet
- [ ] Database not exposed publicly
- [ ] Regular backups configured (see below)
- [ ] Log aggregation configured
- [ ] Monitoring alerts for error rate, latency, disk usage

---

## Backup & Restore

### Automated Backup (cron)
```bash
# Daily at 03:00
0 3 * * * /opt/doc-intelligence/backup.sh
```

### `deploy/backup.sh`
```bash
#!/bin/bash
set -euo pipefail
TIMESTAMP=$(date +%Y%m%d-%H%M%S)
BACKUP_DIR="/opt/backups/doc-intelligence"
mkdir -p "$BACKUP_DIR"

# Database
docker compose exec -T postgres pg_dump -U postgres docintel | gzip > "$BACKUP_DIR/db-$TIMESTAMP.sql.gz"

# MinIO (documents)
docker run --rm --network doc-intelligence_default \
  -v "$BACKUP_DIR:/backup" minio/mc mirror local/docintel-documents /backup/minio-$TIMESTAMP

# Keep last 30 days
find "$BACKUP_DIR" -type f -mtime +30 -delete
```

### Restore
```bash
# Database
gunzip -c backup/db-20261204-030000.sql.gz | docker compose exec -T postgres psql -U postgres docintel

# MinIO
docker run --rm --network doc-intelligence_default \
  -v /opt/backups/doc-intelligence:/backup minio/mc mirror /backup/minio-20261204-030000 local/docintel-documents
```

---

## Upgrades

### Zero-Downtime (Rolling)
```bash
# 1. Pull new images
docker compose pull

# 2. Run migrations (api will be briefly unavailable)
docker compose run --rm migrate

# 3. Restart api + web (rolling if using multiple replicas)
docker compose up -d --no-deps api web
```

### Breaking Migrations
If Alembic migration requires downtime:
```bash
docker compose stop api web worker
docker compose run --rm migrate
docker compose up -d api web worker
```

---

## Monitoring

### Health Endpoints
| Endpoint | Purpose |
|-----------|---------|
| `GET /health` | Liveness (200 if process alive) |
| `GET /health/ready` | Readiness (DB, Redis, migrations OK) |

### Logs
```bash
# All services
docker compose logs -f

# Specific service
docker compose logs -f api
docker compose logs -f worker
```

### Structured Logs (JSON)
Set `LOG_JSON=true` and `LOG_LEVEL=INFO` in `.env`. Forward to Loki, Elasticsearch, or Datadog.

### Metrics (Prometheus)
The app exposes `/metrics` (when enabled). Key metrics:
- `rag_questions_total` (counter)
- `rag_retrieval_duration_seconds` (histogram)
- `rag_generation_duration_seconds` (histogram)
- `rag_answer_mode_total` (counter: llm/extractive/refused)
- `job_duration_seconds` (histogram)
- `db_pool_usage` (gauge)

---

## Scaling

### Horizontal API Scaling
```yaml
# docker-compose.override.yml
services:
  api:
    deploy:
      replicas: 3
```
- Requires `EVENT_BACKEND=redis` and `JOB_BACKEND=external`
- Use sticky sessions for SSE streaming or use Redis-backed events

### Worker Scaling
```bash
# Increase concurrency per worker
WORKER_CONCURRENCY=8

# Run multiple worker containers
docker compose up -d --scale worker=3
```

### Database
- Connection pooling via `DB_POOL_SIZE` / `DB_MAX_OVERFLOW`
- Read replicas for heavy analytical queries (configure separately)

---

## Troubleshooting

### API won't start
```bash
docker compose logs api
# Common: JWT_SECRET too short, DB not ready, migration failed
```

### Ingestion stuck
```bash
docker compose logs worker
# Check job status: GET /api/v1/jobs?status=running
```

### High memory usage
- Reduce `RAG_CHUNK_SIZE` / `RAG_CANDIDATE_K`
- Disable local embeddings if not needed
- Limit `WORKER_CONCURRENCY`

### Caddy TLS issues
```bash
# Test domain resolution
dig +short your.domain.com

# Check Caddy logs
docker compose logs caddy
```

---

## Environment-Specific Configs

### Development (`.env` with `ENVIRONMENT=dev`)
- `LOG_JSON=false`
- `COOKIE_SECURE=false`
- `EMAIL_BACKEND=console`
- `JOB_BACKEND=embedded`
- Self-signed TLS via Caddy local CA

### Staging (`.env.staging`)
- Real domain with TLS
- Reduced resources
- `LOG_LEVEL=DEBUG`
- Test LLM provider keys

### Production (`.env.prod`)
- All security settings enforced
- `LOG_JSON=true`
- External managed services (RDS, ElastiCache, S3)
- Monitoring & alerting configured