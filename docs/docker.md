# Docker quick start
From the repository root, create local writable directories and a private environment file:
```bash
mkdir -p data/raw artifacts
umask 077
if [ ! -f .env ]; then
  printf 'AMIR_COLLECTOR_TOKEN=%s\nHOST_UID=%s\nHOST_GID=%s\n' "$(openssl rand -hex 32)" "$(id -u)" "$(id -g)" > .env
fi
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker compose exec dashboard python -m pytest -q
```
Dashboard: http://127.0.0.1:8501. API: http://127.0.0.1:8030/docs.
MT5 stays on the host. Configure the EA endpoint http://127.0.0.1:8030/bars and the token from .env privately. See live-collector.md for broker time offset limitations.
Training (requires a real closed M15 CSV):
```bash
docker compose --profile research run --rm trainer python -m assistant.train --csv data/raw/XAUUSD_M15.csv --out artifacts/direction-v1
```
Both services share host directories data and artifacts; stopping containers does not delete them. Back up SQLite using its backup API or stop ingestion before copying. The trainer is CPU-only, limited to 2 CPUs and 3 GiB; large datasets may require adjustment. One common image includes TensorFlow for simplicity. Ports bind only to localhost. Health checks verify HTTP availability, not ingestion or prediction quality. No automatic orders. Docker build and runtime tests require local verification.
