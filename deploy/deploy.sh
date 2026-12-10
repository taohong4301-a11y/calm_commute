#!/usr/bin/env bash
# Deploy Calm Commute Tokyo to a VPS over SSH.
#
#   ./deploy/deploy.sh user@your-vps.example.com
#   ./deploy/deploy.sh user@host /opt/calm-commute        # custom path
#
# What it does, in order:
#   1. checks you can reach the host and that Docker is there
#   2. rsyncs the project (excluding cache, .env and local junk)
#   3. makes sure a .env exists on the server (creates from .env.example)
#   4. builds and restarts the container
#   5. waits for /healthz and reports
#
# It never copies your local .env, so secrets stay where you put them.
# Edit the server's /opt/calm-commute/.env to set ODPT_KEY.

set -euo pipefail

HOST="${1:-}"
REMOTE_DIR="${2:-/opt/calm-commute}"

if [[ -z "$HOST" ]]; then
  echo "usage: $0 user@host [remote-dir]" >&2
  exit 2
fi

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
say() { printf '\033[36m==>\033[0m %s\n' "$*"; }
die() { printf '\033[31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

say "Checking $HOST"
ssh -o BatchMode=yes -o ConnectTimeout=10 "$HOST" true \
  || die "Cannot SSH to $HOST non-interactively. Set up a key first (ssh-copy-id $HOST)."

ssh "$HOST" 'command -v docker >/dev/null' \
  || die "Docker is not installed on $HOST. Install it: curl -fsSL https://get.docker.com | sudo sh"

ssh "$HOST" 'docker compose version >/dev/null 2>&1' \
  || die "The Docker Compose plugin is missing on $HOST. Install docker-compose-plugin."

say "Creating $REMOTE_DIR"
ssh "$HOST" "sudo mkdir -p '$REMOTE_DIR' && sudo chown \$(id -u):\$(id -g) '$REMOTE_DIR'"

say "Syncing project"
rsync -az --delete \
  --exclude '.git' \
  --exclude 'cache/' \
  --exclude '__pycache__/' \
  --exclude '*.pyc' \
  --exclude '.env' \
  --exclude '.claude/' \
  "$HERE/" "$HOST:$REMOTE_DIR/"

say "Ensuring .env exists on the server"
ssh "$HOST" "cd '$REMOTE_DIR' && [ -f .env ] || cp .env.example .env"

say "Building and starting"
ssh "$HOST" "cd '$REMOTE_DIR' && docker compose up -d --build"

say "Waiting for health"
ok=0
for _ in $(seq 1 30); do
  if ssh "$HOST" "curl -fsS http://127.0.0.1:8000/healthz >/dev/null 2>&1"; then ok=1; break; fi
  sleep 2
done

if [[ "$ok" != 1 ]]; then
  echo
  die "App did not become healthy. Logs:
  ssh $HOST 'cd $REMOTE_DIR && docker compose logs --tail 60'"
fi

STATUS=$(ssh "$HOST" "curl -fsS http://127.0.0.1:8000/healthz")
say "Healthy: $STATUS"

cat <<EOF

Done. The app is listening on 127.0.0.1:8000 on $HOST.

Next, if you have not already:
  1. Put nginx in front so it is reachable from the internet:
       ssh $HOST
       sudo cp $REMOTE_DIR/deploy/nginx.conf /etc/nginx/sites-available/calm-commute
       sudo ln -s /etc/nginx/sites-available/calm-commute /etc/nginx/sites-enabled/
       # edit the file and replace calm.example.com with your domain
       sudo nginx -t && sudo systemctl reload nginx
       sudo certbot --nginx -d your.domain

  2. Add your ODPT key to switch on live data:
       ssh $HOST "cd $REMOTE_DIR && nano .env"        # set ODPT_KEY=...
       ssh $HOST "cd $REMOTE_DIR && docker compose restart"

  3. Check it is live:
       curl https://your.domain/api/status | head
EOF
