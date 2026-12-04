# Snip: a link shortener built from small services

Snip turns long addresses into short links such as `/r/k3X9pQ`, redirects visitors to the original address and counts every click. It is the application for the home assignments of the course Containerized Architecture (SEEU, 2026/2027).

The code works. Your job in the assignments is to package, connect and run it: first with Docker Compose, then on Kubernetes. You should not need to change any application code.

## Architecture

```mermaid
flowchart TB
    B([browser]) --> G[gateway]
    G -- "/" --> W[web]
    G -- "/api/links" --> L[links]
    G -- "/r/*" --> R[redirect]
    G -- "/api/stats" --> A[analytics]
    L --> LDB[(links-db)]
    R -- "cache miss: HTTP" --> L
    R -- "cache + click events" --> RD[(redis)]
    WK[analytics-worker] -- "reads events" --> RD
    WK -- writes --> ADB[(analytics-db)]
    A --> ADB
    A -. "backlog" .-> RD
    C[/cleanup job/] -. "internal API" .-> L
    C -. "internal API" .-> A
```

What happens when someone opens a short link:

1. The gateway sends `/r/<code>` to **redirect**.
2. redirect looks the code up in **redis**. On a miss it asks **links** over HTTP and caches the answer for `CACHE_TTL_SECONDS`.
3. redirect answers `302 Found` immediately and adds a click event to the Redis Stream `clicks`.
4. Later, an **analytics-worker** reads the event and writes it to **analytics-db**. Several workers can share the work.
5. The **analytics** service answers statistics questions from analytics-db.

Three rules of the design matter for deployment:

- Each database belongs to one part of the system. Only links uses links-db. Only analytics and analytics-worker use analytics-db. redirect never connects to a database.
- Counting is asynchronous. If the workers stop, redirects keep working and the events wait in the stream.
- Redis is optional for redirects. If it is down, redirect asks links directly (slower) and the click is not counted.

## Services

| Service | Folder | Kind | Port | Talks to |
|---|---|---|---|---|
| gateway | services/gateway | nginx reverse proxy | 80 | web, links, redirect, analytics |
| web | services/web | React app, static files | 80 | (none; the browser calls the gateway) |
| links | services/links | FastAPI | 8000 | links-db |
| redirect | services/redirect | FastAPI | 8000 | redis, links |
| analytics | services/analytics | FastAPI | 8000 | analytics-db, redis |
| analytics-worker | services/analytics-worker | Python process | 8001 (health and metrics only) | redis, analytics-db |
| cleanup | services/cleanup | Python script, exits when done | none | links, analytics |
| links-db | (image `postgres:16-alpine`) | PostgreSQL | 5432 | |
| analytics-db | (image `postgres:16-alpine`) | PostgreSQL | 5432 | |
| redis | (image `redis:7-alpine`) | Redis | 6379 | |

links and analytics create their tables when they start. If their database is not reachable at that moment, they exit with an error.

## Configuration

Every service reads its settings from environment variables. Any `*_PASSWORD` can instead be given as a file path in `*_PASSWORD_FILE`, which is how Docker and Kubernetes secrets are mounted.

### links

| Variable | Default | Meaning |
|---|---|---|
| `DB_HOST`, `DB_PORT` | `localhost`, `5432` | links-db address |
| `DB_NAME`, `DB_USER` | (none) | database and user |
| `DB_PASSWORD` or `DB_PASSWORD_FILE` | (none) | database password |
| `CODE_LENGTH` | `6` | length of generated codes |
| `DEFAULT_EXPIRY_DAYS` | `0` | expiry when the user gives none; 0 means never |

### redirect

| Variable | Default | Meaning |
|---|---|---|
| `LINKS_URL` | `http://links:8000` | where the links service is |
| `REDIS_HOST`, `REDIS_PORT` | `redis`, `6379` | Redis address |
| `CACHE_TTL_SECONDS` | `60` | how long a looked-up link stays in the cache |
| `STREAM_NAME` | `clicks` | Redis Stream for click events |

### analytics and analytics-worker

| Variable | Default | Meaning |
|---|---|---|
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` or `DB_PASSWORD_FILE` | | analytics-db, as for links |
| `REDIS_HOST`, `REDIS_PORT` | `redis`, `6379` | Redis address |
| `STREAM_NAME`, `GROUP_NAME` | `clicks`, `analytics` | stream and consumer group |
| `BATCH_SIZE` (worker) | `100` | events read at a time |
| `PROCESSING_DELAY_MS` (worker) | `0` | artificial delay per event, to simulate a slow worker |
| `PORT` (worker) | `8001` | port of the worker's health and metrics endpoints |

### cleanup

| Variable | Default | Meaning |
|---|---|---|
| `LINKS_URL`, `ANALYTICS_URL` | `http://links:8000`, `http://analytics:8000` | services to call |
| `RETENTION_DAYS` | `30` | raw clicks older than this are deleted; daily totals are kept |

### gateway

| Variable | Default in the image | Meaning |
|---|---|---|
| `DNS_RESOLVER` | `127.0.0.11` | DNS server nginx uses to find services (Docker's embedded DNS) |
| `WEB_UPSTREAM` | `web:80` | |
| `LINKS_UPSTREAM` | `links:8000` | |
| `REDIRECT_UPSTREAM` | `redirect:8000` | |
| `ANALYTICS_UPSTREAM` | `analytics:8000` | |

All services also accept `LOG_LEVEL` (default `INFO`) and `APP_VERSION`.

## Endpoints

Routed by the gateway:

| Path | Service | Purpose |
|---|---|---|
| `/` | web | the user interface |
| `/api/links` (GET, POST), `/api/links/{code}` (GET, DELETE) | links | manage links; API docs at `/api/links/docs` |
| `/r/{code}` | redirect | follow a short link |
| `/api/stats/{code}`, `/api/stats/summary`, `/api/stats/top` | analytics | statistics; API docs at `/api/stats/docs` |
| `/api/links/_info`, `/r/_info`, `/api/stats/_info` | each | status shown in the "Under the hood" panel |

Not routed by the gateway, for other services and for the platform:

| Path | On | Purpose |
|---|---|---|
| `/healthz` | every HTTP service and the worker | the process is alive |
| `/readyz` | links, redirect, analytics, worker | the service can reach what it depends on |
| `/metrics` | links, redirect, analytics, worker | Prometheus metrics |
| `/internal/...` | links, analytics | used by redirect and cleanup only; the gateway answers 404 |

Every HTTP response carries an `X-Served-By` header with the service name and the container's host name, so you can see which replica answered.

## Generating traffic

`tools/loadgen.py` needs only Python 3. It sends requests to `/r/<code>` for the links that exist and prints which replicas answered:

```
python3 tools/loadgen.py --url http://localhost:8080 --seconds 30 --workers 20
```

## About the Dockerfiles

Every service folder contains a Dockerfile that builds a working image. They were written quickly and contain several common mistakes: they are large, slow to rebuild, insecure, or behave badly when stopped. Improving them is part of Home Assignment 1.
