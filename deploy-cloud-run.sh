#!/usr/bin/env bash
# Deploy the Zero Wazan Zero-Cost JSONL/SSE broker to Google Cloud Run.
#
# Prerequisites:
#   - gcloud CLI installed and authenticated (gcloud auth login)
#   - A GCP project with billing enabled
#   - Cloud Run and Cloud Build APIs enabled
#
# Usage:
#   ./deploy-cloud-run.sh <PROJECT_ID> [REGION] [SERVICE_NAME]
#
# Example:
#   ./deploy-cloud-run.sh my-maldives-project us-central1 zero-wazan-broker

set -euo pipefail

PROJECT_ID="${1:?Usage: $0 <PROJECT_ID> [REGION] [SERVICE_NAME]}"
REGION="${2:-us-central1}"
SERVICE_NAME="${3:-zero-wazan-broker}"
IMAGE="gcr.io/${PROJECT_ID}/${SERVICE_NAME}:latest"

echo "==> Configuring gcloud project: ${PROJECT_ID}"
gcloud config set project "${PROJECT_ID}"
gcloud config set run/region "${REGION}"

echo "==> Enabling required APIs"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com

echo "==> Building and deploying ${SERVICE_NAME} to Cloud Run (${REGION})"
gcloud builds submit --config cloudbuild.yaml \
  --substitutions=_PROJECT_ID="${PROJECT_ID}",_SERVICE_NAME="${SERVICE_NAME}",_REGION="${REGION}"

echo "==> Fetching service URL"
SERVICE_URL=$(gcloud run services describe "${SERVICE_NAME}" \
  --region "${REGION}" \
  --format="value(status.url)")

echo ""
echo "========================================================================"
echo "  Zero Wazan broker is live at: ${SERVICE_URL}"
echo "  POST ${SERVICE_URL}/api/streams/ingest   (buyer intent capture)"
echo "  GET  ${SERVICE_URL}/api/stream           (SSE seller/provider alerts)"
echo "  GET  ${SERVICE_URL}/api/topology         (system health)"
echo "========================================================================"
echo ""
echo "  Test it:"
echo "    curl -X POST ${SERVICE_URL}/api/streams/ingest \\"
echo "      -H 'Content-Type: application/json' \\"
echo "      -d '{\"topic\":\"handyman.demand.signals\",\"event_id\":\"test-001\",\"payload\":{\"intent_kind\":\"good\",\"categories\":[\"goods\"],\"contact\":{\"type\":\"mobile\",\"value\":\"+9607781234\"},\"island\":\"Hulhumalé\",\"budget_mvr\":7000,\"query\":\"12,000 BTU AC\"},\"observed_at\":\"2026-12-06T00:00:00+00:00\"}'"
echo ""
