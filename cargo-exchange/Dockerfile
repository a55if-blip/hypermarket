# Cargo-exchange (operators registry, quotes, broker tasks). Build context = repo root.
#   docker build -f cargo-exchange/Dockerfile -t cargo-exchange .
# Env: CARGO_WRITE_TOKENS (fail-closed), CARGO_HOST=0.0.0.0, CARGO_PORT=8103, CORS_ORIGINS
FROM python:3.13-alpine
WORKDIR /app
COPY cargo-exchange/ ./cargo-exchange/
COPY logistics-network/ ./logistics-network/
RUN adduser -D appuser && chown -R appuser /app/cargo-exchange
USER appuser
EXPOSE 8103
HEALTHCHECK CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8103/health', timeout=5)"
CMD ["python3", "cargo-exchange/api.py"]
