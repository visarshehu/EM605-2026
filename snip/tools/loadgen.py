#!/usr/bin/env python3
"""Send click traffic to Snip's redirect path and report who answered.

    python3 tools/loadgen.py                         # 20 s, 10 workers, all links
    python3 tools/loadgen.py --url http://localhost:8080 --seconds 60 --workers 30
    python3 tools/loadgen.py --codes demo,abc123

Needs only the Python standard library. Redirects are not followed: we only
measure Snip, not the target websites.
"""
import argparse
import collections
import json
import random
import threading
import time
import urllib.error
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


opener = urllib.request.build_opener(NoRedirect)


def hit(url):
    try:
        with opener.open(url, timeout=5) as r:
            return r.status, r.headers.get("X-Served-By", "?")
    except urllib.error.HTTPError as e:          # 302 lands here because we do not follow it
        return e.code, e.headers.get("X-Served-By", "?")
    except Exception:
        return "error", "-"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8080", help="gateway address")
    ap.add_argument("--seconds", type=int, default=20)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--codes", help="comma-separated codes; default: every link in the system")
    a = ap.parse_args()

    if a.codes:
        codes = a.codes.split(",")
    else:
        with urllib.request.urlopen(f"{a.url}/api/links?limit=200", timeout=5) as r:
            codes = [l["code"] for l in json.load(r)]
    if not codes:
        raise SystemExit("No links yet: create a few in the web UI first.")

    status, served = collections.Counter(), collections.Counter()
    lock, latencies = threading.Lock(), []
    stop = time.time() + a.seconds

    def worker():
        while time.time() < stop:
            t = time.perf_counter()
            code, by = hit(f"{a.url}/r/{random.choice(codes)}")
            with lock:
                status[code] += 1
                served[by] += 1
                latencies.append(time.perf_counter() - t)

    threads = [threading.Thread(target=worker) for _ in range(a.workers)]
    print(f"{a.workers} workers for {a.seconds} s against {a.url}/r/<code> ({len(codes)} codes)")
    for t in threads: t.start()
    for t in threads: t.join()

    n = sum(status.values())
    latencies.sort()
    p = lambda q: latencies[int(q * (len(latencies) - 1))] * 1000
    print(f"\nrequests: {n}  ({n / a.seconds:.0f}/s)   p50 {p(.5):.0f} ms   p95 {p(.95):.0f} ms")
    print("status codes:", dict(status))
    print("served by:")
    for by, c in served.most_common():
        print(f"  {by:40} {c}")


if __name__ == "__main__":
    main()
