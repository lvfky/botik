#!/usr/bin/env bash
# Deploy ДипломатAI to a VPS via SSH.
#
# Usage:
#   ./scripts/deploy.sh user@your-server.com
#
# Requirements on the server:
#   - Docker + Docker Compose v2 installed
#   - .env file already placed at $REMOTE_DIR/.env
#
# First deploy: script will create the directory and copy .env automatically.

set -euo pipefail

REMOTE="${1:?Usage: $0 user@host}"
REMOTE_DIR="/opt/diplomat-ai"

echo "==> Syncing code to $REMOTE:$REMOTE_DIR"
rsync -az --delete \
  --exclude='.git' \
  --exclude='.env' \
  --exclude='__pycache__' \
  --exclude='*.pyc' \
  --exclude='postgres_data' \
  ./ "$REMOTE:$REMOTE_DIR/"

echo "==> Building and restarting containers"
ssh "$REMOTE" "
  set -e
  cd $REMOTE_DIR
  docker compose pull --quiet || true
  docker compose up -d --build
  docker compose exec -T bot alembic upgrade head
  docker compose ps
"

echo "==> Deploy complete"
