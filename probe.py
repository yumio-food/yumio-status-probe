#!/usr/bin/env python3
"""External uptime probe of the Yumio network (runs in GitHub Actions, outside the VPS).

status.yumio.food has an internal probe on the VPS that asks each app at its origin. It cannot see the VPS itself
going down, nor Cloudflare or DNS problems. This probe checks the *public* URL of every host from GitHub's servers,
the way a visitor does, and publishes the result to GitHub Pages as external.json (same format as the internal
status.json, plus each target's url), with the last check and daily aggregates for 90 days.

Usage: probe.py --targets-url URL --prev prev.json --out site/external.json
The host list comes from status.yumio.food/targets.json; when that is unreachable (the VPS is down), the previous
result's list is used, so an outage is still recorded.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

VERSION = 1
KEEP_DAYS = 90
SLOW_MS = 8000  # from another continent through Cloudflare - more headroom than the internal probe's 5 s
USER_AGENT = "YumioStatusExternal/1.0 (+https://github.com/yumio-food/yumio-status-probe)"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is an answer (a login redirect means the app is up)."""

    def redirect_request(self, *args, **kwargs):  # noqa: D102
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def check(url: str, timeout: float) -> dict:
    """One request: up = 2xx with a body, or 3xx. Returns {ok, code, ms, error?}."""
    start = time.monotonic()
    code, body, error = 0, b"", None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*"})
        with _OPENER.open(req, timeout=timeout) as res:
            code = res.status
            body = res.read(4096)
    except urllib.error.HTTPError as exc:
        code = exc.code
    except Exception as exc:  # timeout, DNS, TLS, reset
        error = type(exc).__name__
    ms = int((time.monotonic() - start) * 1000)
    ok = (200 <= code < 300 and len(body.strip()) > 0) or 300 <= code < 400
    result = {"ok": ok, "code": code, "ms": ms}
    if error:
        result["error"] = error
    elif not ok and 200 <= code < 300:
        result["error"] = "EmptyBody"
    return result


def probe(url: str, timeout: float, retry_delay: float = 5.0) -> dict:
    """Checks a URL, retrying once so a single dropped request is not an outage."""
    first = check(url, timeout)
    if first["ok"]:
        return first
    time.sleep(retry_delay)
    return check(url, timeout)


def state_of(result: dict) -> str:
    """up, slow (answered but slower than SLOW_MS) or down."""
    if not result["ok"]:
        return "down"
    return "slow" if result["ms"] >= SLOW_MS else "up"


def merge(previous: dict | None, targets: list[dict], results: dict[str, dict], now: datetime) -> dict:
    """New external.json from the previous one and this round (days: [date, checks, up, slow, sumMs])."""
    prev_targets = (previous or {}).get("targets", {}) if (previous or {}).get("version") == VERSION else {}
    today = now.strftime("%Y-%m-%d")
    oldest = (now - timedelta(days=KEEP_DAYS - 1)).strftime("%Y-%m-%d")
    at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    out: dict = {}
    for target in targets:
        key = target["key"]
        res = results.get(key)
        prev = prev_targets.get(key, {})
        days = [d for d in prev.get("days", []) if d[0] >= oldest]
        entry = {"url": target["url"], "kind": target.get("kind", "page"), "last": prev.get("last"), "days": days}
        if res is not None:
            state = state_of(res)
            last = {"state": state, "code": res["code"], "ms": res["ms"], "at": at}
            if "error" in res:
                last["error"] = res["error"]
            entry["last"] = last
            if not days or days[-1][0] != today:
                days.append([today, 0, 0, 0, 0])
            day = days[-1]
            day[1] += 1
            if state != "down":
                day[2] += 1
                day[4] += res["ms"]
            if state == "slow":
                day[3] += 1
        out[key] = entry
    return {"version": VERSION, "source": "external", "generatedAt": at, "intervalMin": 10, "targets": out}


def load_targets(url: str, previous: dict | None) -> list[dict]:
    """The host list from status.yumio.food, or - when the VPS does not answer - from the previous result."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=20) as res:
            targets = json.loads(res.read())
        if isinstance(targets, list) and targets:
            return targets
    except Exception as exc:  # noqa: BLE001
        print(f"targets.json unreachable ({type(exc).__name__}) - using the previous host list", file=sys.stderr)
    prev = (previous or {}).get("targets", {})
    return [{"key": k, "url": v["url"], "kind": v.get("kind", "page")} for k, v in prev.items() if v.get("url")]


def main(argv: list[str]) -> int:
    """One probing round."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--targets-url", default="https://status.yumio.food/targets.json")
    parser.add_argument("--prev", default="prev.json")
    parser.add_argument("--out", default="site/external.json")
    parser.add_argument("--timeout", type=float, default=20)
    args = parser.parse_args(argv)

    try:
        with open(args.prev) as fh:
            previous = json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        previous = None

    targets = load_targets(args.targets_url, previous)
    if not targets:
        print("no targets and no previous result - nothing to check", file=sys.stderr)
        return 1
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {t["key"]: pool.submit(probe, t["url"], args.timeout) for t in targets}
        results = {k: f.result() for k, f in futures.items()}

    with open(args.out, "w") as fh:
        json.dump(merge(previous, targets, results, datetime.now(timezone.utc)), fh, separators=(",", ":"))
    down = sorted(k for k, r in results.items() if not r["ok"])
    print(f"checked {len(results)} hosts, down: {', '.join(down) or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
