"""cleanup: a batch task. Asks the links service to delete expired links and the
analytics service to delete raw clicks older than RETENTION_DAYS, then exits.
It talks to both through their internal APIs and never touches a database."""
import logging
import sys

import httpx

from .common import env, env_int

LINKS_URL = env("LINKS_URL", "http://links:8000")
ANALYTICS_URL = env("ANALYTICS_URL", "http://analytics:8000")
RETENTION_DAYS = env_int("RETENTION_DAYS", 30)

logging.basicConfig(level=env("LOG_LEVEL", "INFO"), format="%(asctime)s cleanup %(levelname)s %(message)s")
log = logging.getLogger("cleanup")
logging.getLogger("httpx").setLevel(logging.WARNING)


def main() -> int:
    try:
        with httpx.Client(timeout=30) as http:
            links = http.delete(f"{LINKS_URL}/internal/expired")
            links.raise_for_status()
            clicks = http.delete(f"{ANALYTICS_URL}/internal/clicks",
                                 params={"older_than_days": RETENTION_DAYS})
            clicks.raise_for_status()
    except httpx.HTTPError as e:
        log.error("cleanup failed: %s", e)
        return 1                      # non-zero exit: the platform may retry
    log.info("expired links deleted: %s; raw clicks older than %s days deleted: %s",
             links.json()["deleted"], RETENTION_DAYS, clicks.json()["deleted"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
