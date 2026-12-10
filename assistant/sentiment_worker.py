"""Refresh saved provider reports through the existing analysis API."""
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

PROVIDERS = ("gemini", "groq", "cloudflare")
log = logging.getLogger("sentiment-worker")


def request_json(url, *, payload=None):
    request = url if payload is None else Request(
        url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}
    )
    with urlopen(request, timeout=155 if payload is not None else 10) as response:
        return json.load(response)


def provider_backoff(url, interval, headline_interval, failures):
    try:
        delay, attempted = refresh(url, interval, headline_interval)
        return delay, 60 if attempted else 0, 0 if attempted else failures
    except HTTPError as exc:
        with exc:
            try:
                reason = json.load(exc).get("reason", "")
            except ValueError:
                reason = ""
        if reason in {"COOLDOWN", "COOLDOWN_5_MIN", "RUNNING", "ANALYSIS_RUNNING"}:
            return 60, 60, failures
        upstream = re.search(r"_HTTP_(\d{3})$", str(reason))
        status = int(upstream[1]) if upstream else exc.code
        base = 3600 if status == 429 else 21600 if status in {401, 403} else 900
        log.warning("%s returned HTTP %s (%s)", url, status, reason)
    except (URLError, OSError, ValueError) as exc:
        base = 900
        log.warning("%s refresh failed (%s)", url, type(exc).__name__)
    pause = min(86400, base * 2 ** min(failures, 7))
    log.warning("Pausing scheduled requests to this provider for %ss", pause)
    return interval, pause, failures + 1


def refresh(url, interval, headline_interval):
    state = request_json(url)
    if not state.get("configured"):
        return interval, False
    now = datetime.now(timezone.utc)
    next_analysis = state.get("next_analysis_at")
    created_at = state.get("created_at")
    cooldown = (datetime.fromisoformat(next_analysis) - now).total_seconds() if next_analysis else 0
    freshness = interval - (now - datetime.fromisoformat(created_at)).total_seconds() if created_at else 0
    delay = max(state.get("retry_after", 0), cooldown, freshness)
    if delay > 0:
        return delay, False
    result = request_json(url, payload={"headline_refresh_seconds": headline_interval})
    log.info("%s saved at %s", url, result.get("created_at"))
    return interval, True


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    api = os.getenv("MARKET_API", "http://market-api:8030").rstrip("/")
    headline_interval = max(300, int(os.getenv("AI_HEADLINE_REFRESH_SECONDS", "5400")))
    technical_interval = max(300, int(os.getenv("AI_TECHNICAL_REFRESH_SECONDS", "1200")))
    jobs = {}
    provider_state = dict.fromkeys(PROVIDERS, (0, 0))
    for provider in PROVIDERS:
        jobs[f"{api}/{provider}/skills"] = (provider, 0)
    log.info("Refreshing %d providers: technical every %ss, including headlines when at least %ss old", len(PROVIDERS), technical_interval, headline_interval)
    while True:
        for url, (provider, due) in jobs.items():
            started = time.monotonic()
            paused_until, failures = provider_state[provider]
            if started >= max(due, paused_until):
                delay, pause, failures = provider_backoff(url, technical_interval, headline_interval, failures)
                jobs[url] = (provider, started + delay)
                provider_state[provider] = (time.monotonic() + pause, failures)
        time.sleep(10)


if __name__ == "__main__":
    main()
