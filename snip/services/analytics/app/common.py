"""Small helpers shared by the Snip Python services (each service has its own copy)."""
import os
import socket
import time

from prometheus_client import Counter, Histogram

HOSTNAME = socket.gethostname()   # container or Pod name: shows which replica answered
VERSION = os.getenv("APP_VERSION", "1.0.0")


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default)


def env_int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def secret(name: str, default: str = "") -> str:
    """Read NAME_FILE if it is set (Compose secret or Kubernetes Secret volume), else NAME."""
    path = os.getenv(f"{name}_FILE")
    if path:
        with open(path) as f:
            return f.read().strip()
    return os.getenv(name, default)


def pg_dsn() -> str:
    return (f"host={env('DB_HOST', 'localhost')} port={env('DB_PORT', '5432')} "
            f"dbname={env('DB_NAME')} user={env('DB_USER')} "
            f"password={secret('DB_PASSWORD')} connect_timeout=3")


REQUESTS = Counter("http_requests_total", "HTTP requests", ["service", "method", "path", "status"])
LATENCY = Histogram("http_request_duration_seconds", "HTTP request latency", ["service", "path"])


def add_metrics_middleware(app, service: str):
    @app.middleware("http")
    async def metrics(request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        route = request.scope.get("route")
        path = route.path if route else "unmatched"
        REQUESTS.labels(service, request.method, path, response.status_code).inc()
        LATENCY.labels(service, path).observe(time.perf_counter() - start)
        response.headers["X-Served-By"] = f"{service}/{HOSTNAME}"
        return response
