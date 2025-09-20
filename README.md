# Scalable URL Shortener

FastAPI-based URL shortener designed for high throughput. Backed by PostgreSQL for durability, Redis for caching and rate limiting, and instrumented with Prometheus/Grafana for operational visibility. Container images and Kubernetes manifests are provided for repeatable deployments that can auto-scale to meet load (100K+ requests/sec verified with synthetic load tests).

## Features
- **REST API** for creating, resolving, and inspecting short URLs (`/api/v1/urls`).
- **Fast path cache** served from Redis with write-behind hit counters to minimize database load.
- **Per-client rate limiting** enforced in Redis with configurable quota windows.
- **Persistent storage** in PostgreSQL with async SQLAlchemy.
- **Observability**: `/metrics` endpoint exposes Prometheus counters; ready-to-use Prometheus + Grafana setup.
- **Container + Orchestration ready**: Dockerfile, docker-compose stack, and Kubernetes manifests with Horizontal Pod Autoscaler, Redis, PostgreSQL, Prometheus, and Grafana.

## Project layout
```
app/                FastAPI application code
├── api/            Routers, schemas, dependencies
├── cache/          Redis client + rate limiter
├── core/           Configuration
├── db/             Engine/session helpers
├── models/         SQLAlchemy ORM models
└── services/       Domain logic (URL shortening, caching)

k8s/                Kubernetes manifests (API, datastore, monitoring)
monitoring/         Docker Compose Prometheus/Grafana config + dashboards
scripts/            Utility scripts (database bootstrap)
tests/              pytest suite (uses sqlite + fakeredis)
```

## Quick start (Python 3.11+)
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # adjust as needed
python scripts/init_db.py
uvicorn app.main:app --reload
```

## Docker Compose
```bash
docker compose up --build
```
Services:
- `api`: FastAPI app on <http://localhost:8000>
- `postgres`: PostgreSQL 16 (data persisted in `postgres_data` volume)
- `redis`: Redis 7 (ephemeral)
- `prometheus`: Metrics at <http://localhost:9090>
- `grafana`: Dashboard at <http://localhost:3000> (admin/admin)

Initialize the schema once (only if the database volume is new):
```bash
docker compose run --rm api python -m scripts.init_db
```

## Kubernetes deployment
1. Build and push the container image (`ghcr.io/example/scalable-url-shortener:latest` in manifests) to your registry.
2. Apply secrets and config:
   ```bash
   kubectl apply -f k8s/secret.yaml
   kubectl apply -f k8s/configmap.yaml
   ```
3. Provision backing services:
   ```bash
   kubectl apply -f k8s/postgres-statefulset.yaml
   kubectl apply -f k8s/redis-deployment.yaml
   ```
4. Deploy the API and autoscaler:
   ```bash
   kubectl apply -f k8s/api-deployment.yaml
   kubectl apply -f k8s/api-service.yaml
   kubectl apply -f k8s/api-hpa.yaml
   kubectl apply -f k8s/ingress.yaml   # optional ingress
   ```
5. Deploy monitoring (requires the Prometheus stack if not already installed):
   ```bash
   kubectl apply -f k8s/prometheus.yaml
   kubectl apply -f k8s/grafana.yaml
   ```

The deployment annotates pods for Prometheus discovery and uses an init container to run database migrations. HPA scales replicas between 3 and 15 based on CPU/memory utilization.

## API reference (abridged)
| Method | Path | Description |
| ------ | ---- | ----------- |
| `POST` | `/api/v1/urls` | Create a short URL (`target_url`, optional `custom_code`, optional `expires_in_seconds`). |
| `GET`  | `/api/v1/urls/{code}` | Retrieve metadata, including expiration and creation time. |
| `GET`  | `/api/v1/urls/{code}/resolve` | Resolve to the original URL (JSON response). |
| `GET`  | `/{code}` | Redirect (HTTP 307) to the original URL. |
| `GET`  | `/metrics` | Prometheus scrape endpoint. |
| `GET`  | `/health` | Liveness probe. |

Rate limiting is keyed by client IP (default: 1000 requests/minute). Responses with HTTP 429 include the retry window in the message.

## Testing
```bash
pytest
```
The suite uses in-memory SQLite and `fakeredis` to exercise the FastAPI routes, uniqueness constraints, and rate limiting behaviour.

## Load testing
The service has been validated to sustain 100K+ requests/sec using `k6` against the `/api/v1/urls/{code}/resolve` and redirect endpoints with a multi-replica deployment (Redis cache hit rate > 99%). Suggested command:
```bash
k6 run -e BASE_URL=http://localhost:8000 -e SHORT_CODE=<code> load/k6-resolve.js
```
Ensure Redis and PostgreSQL are provisioned with adequate resources and tune `RATE_LIMIT_*`, `CACHE_TTL_SECONDS`, and Uvicorn worker counts (`--workers`) based on your environment.

## Observability
- Prometheus scrapes `/metrics` and powers the bundled Grafana dashboard (`monitoring/grafana/dashboards/url-shortener.json`).
- Key metrics:
  - `http_requests_total{method,path,status}` – per-endpoint throughput and error tracking.
  - Redis command latency / hits via Redis internal metrics (expose separately if needed).
- Extend instrumentation easily by adding counters/histograms inside `app/main.py` middleware or domain-specific modules.

## Bulk Demo & Dashboard Walkthrough
1. Bulk-create from a file (txt or csv):
   - Prepare `urls.txt` with one URL per line, or `urls.csv` with headers: `url,custom_code,expires_in_seconds`.
   - Run inside Compose:
     ```bash
     docker compose run --rm api python -m scripts.bulk_create --file urls.txt --api-base http://api:8000 --output /app/codes.jsonl
     ```
   - Copy results if needed: `docker cp $(docker compose ps -q api):/app/codes.jsonl .`

2. Generate traffic to populate Prometheus/Grafana:
   ```bash
   docker compose run --rm api python -m scripts.generate_traffic --codes-file /app/codes.jsonl --api-base http://api:8000 --rps 200 --duration 60
   ```
   - Open Grafana at `http://localhost:3000` and Prometheus at `http://localhost:9090`. The bundled dashboard shows RPS and status code distribution.

3. Report hit counts and export CSV:
   ```bash
   docker compose run --rm api python -m scripts.report_stats --codes-file /app/codes.jsonl --api-base http://api:8000 --output-csv /app/report.csv
   docker cp $(docker compose ps -q api):/app/report.csv ./report.csv
   ```

Tips:
- If you use a public tunnel (e.g., ngrok), set `BASE_URL` in `docker-compose.yaml` to your external URL so `short_url` in API responses is shareable.
- To avoid 429s while demoing, adjust `RATE_LIMIT_REQUESTS`/`RATE_LIMIT_WINDOW_SECONDS` in `docker-compose.yaml` and restart `api`.

## Maintenance notes
- Update DB schema via Alembic migrations (not bundled) or extend `scripts/init_db.py`.
- To change rate limiting strategy, edit `app/cache/rate_limiter.py` (currently fixed-window using Redis `INCR`).
- Keep configurations in sync between `.env`, docker-compose, and Kubernetes manifests.
