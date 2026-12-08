# Cloud Run deployment for the Zero Wazan Zero-Cost JSONL/SSE broker.
# stdlib-only Python — no third-party packages, no broker daemon, $0 broker cost.
FROM python:3.13-slim

WORKDIR /app

# Zero Wazan kernel (broker + matchers)
COPY zero-wazan-kernel/ ./zero-wazan-kernel/

# Aggregator database + stdlib modules. stream_server.py imports feed_ingest
# and store from aggregator/ (/api/search, /api/sellers/submit), so the .py
# files must ship too — copying only aggregator.db breaks startup with
# ModuleNotFoundError after Phase 3.
COPY aggregator/ ./aggregator/

# Cloud Run injects PORT; stream_server.py reads it via os.environ.get("PORT")
ENV PORT=8080
ENV PYTHONUNBUFFERED=1

EXPOSE 8080

CMD ["python3", "zero-wazan-kernel/stream_server.py", "--host", "0.0.0.0"]
