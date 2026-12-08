# Live-commerce SSE service (stdlib only).
FROM python:3.13-slim

WORKDIR /app

COPY live-commerce/ ./live-commerce/

ENV PORT=8080 \
    PYTHONUNBUFFERED=1

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=3)"

CMD ["python3", "live-commerce/server.py", "--host", "0.0.0.0", "--db", "/data/live.db"]
