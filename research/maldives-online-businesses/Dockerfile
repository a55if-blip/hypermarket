# 0-cost Maldives online-business pass (Zero Wazan designed container).
# Same stdlib-only philosophy as the broker image: no third-party packages.
FROM python:3.13-slim

WORKDIR /app

COPY osm_pass.py places_pass.py ./

ENV PYTHONUNBUFFERED=1

ENTRYPOINT ["python3", "osm_pass.py"]
