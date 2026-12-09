# Gemini sentiment

The app stores successful headline and technical reports separately for Gemini, Groq, OpenRouter, and Cloudflare. Manual analysis has a five-minute cooldown per provider and report type. Google News RSS supplies headlines from the last 24 hours.

Start the optional background worker:

```sh
docker compose up -d --build --no-deps sentiment-worker
docker compose logs -f sentiment-worker
```

The worker runs with the browser closed. It checks Gemini, Groq, and Cloudflare, refreshing technical reports about every 20 minutes and headlines about every 90 minutes. Set `AI_TECHNICAL_REFRESH_SECONDS` or `AI_HEADLINE_REFRESH_SECONDS` in `.env` and recreate the worker to change the intervals. Both intervals have a five-minute minimum. The worker skips unconfigured providers, recent saved reports, and active cooldowns. Provider limits, network errors, and long requests can delay refreshes. To stop automatic refreshes, run `docker compose stop sentiment-worker`.

The AI Signals page reads the saved results. Automatic refreshes use the same provider credentials, quotas, evidence checks, and storage as manual analysis.

The worker spaces requests to the same provider by at least one minute. After a rate limit, it pauses both report types for that provider for at least one hour. Repeated failures increase the pause up to one day. Backoff state resets when the worker restarts.
