# Hypermarket OS (ledger + E2E orders + dashboard builder). Build context = repo root.
#   docker build -f hypermarket-os/Dockerfile -t hypermarket-os .
# Env (no defaults for secrets — fail-closed): HYPER_WRITE_TOKENS, HYPER_HOST=0.0.0.0, HYPER_PORT=8104, CORS_ORIGINS
FROM python:3.13-alpine
WORKDIR /app
COPY hypermarket-os/ ./hypermarket-os/
COPY logistics-network/ ./logistics-network/
RUN adduser -D appuser && mkdir -p /app/hypermarket-os/data && chown -R appuser /app/hypermarket-os
USER appuser
EXPOSE 8104
HEALTHCHECK CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8104/health', timeout=5)"
CMD ["python3", "hypermarket-os/api.py"]
