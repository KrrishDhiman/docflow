#!/usr/bin/env bash
set -euo pipefail

# GCP deployment script (Cloud Run, Cloud SQL pgvector, Cloud Storage, Secret Manager, IAM)
PROJECT_ID="${GCP_PROJECT_ID:?Set GCP_PROJECT_ID}"
REGION="${GCP_REGION:-us-central1}"
TAG="${IMAGE_TAG:-latest}"
REPO="${REGION}-docker.pkg.dev/${PROJECT_ID}/docflow"

gcloud artifacts repositories create docflow \
  --repository-format=docker \
  --location="${REGION}" \
  --project="${PROJECT_ID}" || true

docker build -t "${REPO}/backend:${TAG}" ./backend
docker build -t "${REPO}/frontend:${TAG}" ./frontend
docker push "${REPO}/backend:${TAG}"
docker push "${REPO}/frontend:${TAG}"

# Run Alembic migrations + LangGraph checkpoint setup as a Cloud Run Job before traffic shift
gcloud run jobs deploy docflow-migrate \
  --image="${REPO}/backend:${TAG}" \
  --region="${REGION}" \
  --project="${PROJECT_ID}" \
  --command="/bin/sh" \
  --args="-c,alembic upgrade head && python -m docflow.db.init_checkpoints"

gcloud run jobs execute docflow-migrate --region="${REGION}" --project="${PROJECT_ID}" --wait

gcloud run deploy docflow-api \
  --image="${REPO}/backend:${TAG}" \
  --region="${REGION}" \
  --project="${PROJECT_ID}" \
  --allow-unauthenticated

gcloud run deploy docflow-worker \
  --image="${REPO}/backend:${TAG}" \
  --region="${REGION}" \
  --project="${PROJECT_ID}" \
  --min-instances=1 \
  --no-cpu-throttling \
  --no-allow-unauthenticated \
  --command="celery" \
  --args="-A,docflow.worker.celery_app,worker,--loglevel=info"

gcloud run deploy docflow-frontend \
  --image="${REPO}/frontend:${TAG}" \
  --region="${REGION}" \
  --project="${PROJECT_ID}" \
  --allow-unauthenticated
