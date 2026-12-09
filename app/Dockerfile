# Static marketplace UI served by Python's stdlib HTTP server.
FROM python:3.13-slim

WORKDIR /app

COPY app/ ./app/

ENV PORT=8080
EXPOSE 8080

CMD ["python3", "app/serve.py"]
