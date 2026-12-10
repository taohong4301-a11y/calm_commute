#!/usr/bin/env bash
# Calm Commute Tokyo - one-shot server setup.
#
# Paste this whole thing into Lightsail's browser SSH window (the orange
# "Connect using SSH" button). No .pem file, no local setup needed.
#
#   curl -fsSL https://raw.githubusercontent.com/<owner>/<repo>/main/deploy/bootstrap.sh | bash
#
# or, for a private repo, clone first with a token and run it locally:
#
#   git clone https://<token>@github.com/<owner>/<repo>.git /opt/calm-commute
#   sudo bash /opt/calm-commute/deploy/bootstrap.sh
#
# It is safe to run more than once: it updates and restarts.

set -euo pipefail

APP_DIR="${APP_DIR:-/opt/calm-commute}"
PORT_INTERNAL=8000
SERVICE=calm-commute

say()  { printf '\n\033[36m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[!]\033[0m %s\n' "$*"; }
die()  { printf '\033[31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

[[ -d "$APP_DIR" ]] || die "No $APP_DIR. Clone the repo there first (see the header of this file)."
cd "$APP_DIR"

# ---------------------------------------------------------------- resources
TOTAL_MB=$(awk '/MemTotal/ {printf "%d", $2/1024}' /proc/meminfo)
say "Server has ${TOTAL_MB} MB RAM"

USE_DOCKER=1
if [[ "$TOTAL_MB" -lt 900 ]]; then
  USE_DOCKER=0
  warn "Under ~1 GB of RAM: building a Docker image here would likely run out of memory."
  warn "Installing directly with a virtualenv + systemd instead. Same app, lighter build."
fi

# Small instances have no swap, which is what actually kills the build.
SWAP_MB=$(awk '/SwapTotal/ {printf "%d", $2/1024}' /proc/meminfo)
say "Swap currently configured: ${SWAP_MB} MB"
if [[ "$SWAP_MB" -lt 512 && "$TOTAL_MB" -lt 2000 && ! -f /swapfile ]]; then
  say "Adding a 2 GB swap file (no swap configured, and RAM is tight)"
  sudo fallocate -l 2G /swapfile 2>/dev/null || sudo dd if=/dev/zero of=/swapfile bs=1M count=2048
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null
  sudo swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

say "Updating package lists"
sudo apt-get update -qq

# -------------------------------------------------------------------- .env
if [[ ! -f .env ]]; then
  say "Creating .env from .env.example"
  cp .env.example .env
  warn "Add ODPT_KEY to $APP_DIR/.env once your token arrives, then re-run this script."
fi

# ------------------------------------------------------------------ deploy
if [[ "$USE_DOCKER" -eq 1 ]]; then
  if ! command -v docker >/dev/null; then
    say "Installing Docker"
    curl -fsSL https://get.docker.com | sudo sh
    sudo usermod -aG docker "$USER" || true
  fi
  say "Building and starting the container"
  sudo docker compose up -d --build
else
  say "Installing Python and nginx"
  sudo apt-get install -y -qq python3-venv python3-pip nginx

  if ! id calm &>/dev/null; then
    sudo useradd --system --home "$APP_DIR" --shell /usr/sbin/nologin calm
  fi

  say "Creating the virtualenv"
  sudo python3 -m venv "$APP_DIR/.venv"
  sudo "$APP_DIR/.venv/bin/pip" install -q --upgrade pip
  sudo "$APP_DIR/.venv/bin/pip" install -q -r requirements.txt

  sudo mkdir -p "$APP_DIR/cache"
  sudo chown -R calm:calm "$APP_DIR/cache"

  # Size the service to the box. Each uvicorn worker loads the whole network
  # graph, so two of them on a 512 MB instance is how you get an OOM kill.
  if   [[ "$TOTAL_MB" -lt 700  ]]; then WORKERS=1; MEMMAX=300M
  elif [[ "$TOTAL_MB" -lt 1200 ]]; then WORKERS=1; MEMMAX=600M
  elif [[ "$TOTAL_MB" -lt 2500 ]]; then WORKERS=2; MEMMAX=1G
  else                                  WORKERS=3; MEMMAX=2G
  fi
  say "Installing the systemd service (${WORKERS} worker(s), MemoryMax=${MEMMAX})"

  sed -e "s/--workers 2/--workers ${WORKERS}/"       -e "s/^MemoryMax=.*/MemoryMax=${MEMMAX}/"       deploy/calm-commute.service | sudo tee /etc/systemd/system/${SERVICE}.service >/dev/null

  sudo systemctl daemon-reload
  sudo systemctl enable --now "$SERVICE"
  sudo systemctl restart "$SERVICE"
fi

# ------------------------------------------------------------------- nginx
if ! command -v nginx >/dev/null; then
  say "Installing nginx"
  sudo apt-get install -y -qq nginx
fi

# Do not assume this server is ours alone. Find anything else already enabled.
OTHERS=()
for f in /etc/nginx/sites-enabled/*; do
  [ -e "$f" ] || continue
  [[ "$(basename "$f")" == "$SERVICE" ]] && continue
  OTHERS+=("$(basename "$f")")
done

HAS_DEFAULT_SERVER=0
if grep -rqs "default_server" /etc/nginx/sites-enabled/ /etc/nginx/conf.d/ 2>/dev/null; then
  grep -rls "default_server" /etc/nginx/sites-enabled/ /etc/nginx/conf.d/ 2>/dev/null     | grep -qv "/${SERVICE}$" && HAS_DEFAULT_SERVER=1
fi

# SERVER_NAME=calm.example.com   -> share port 80, matched by hostname
# PUBLIC_PORT=8080               -> own port, never touches the existing site
SERVER_NAME="${SERVER_NAME:-}"
PUBLIC_PORT="${PUBLIC_PORT:-}"

if [[ ${#OTHERS[@]} -gt 0 && -z "$SERVER_NAME" && -z "$PUBLIC_PORT" ]]; then
  PUBLIC_PORT=8080
  warn "Another site is already enabled here: ${OTHERS[*]}"
  warn "Not touching it. Serving Calm Commute on port ${PUBLIC_PORT} instead."
  warn "To share port 80 by hostname instead, re-run with SERVER_NAME=your.domain"
fi

if [[ -n "$SERVER_NAME" ]]; then
  LISTEN_LINE="listen 80;
    listen [::]:80;"
  NAME_LINE="server_name ${SERVER_NAME};"
  PUBLIC_URL_PORT=""
  say "Configuring nginx for ${SERVER_NAME} on port 80 (sharing with existing sites)"
elif [[ -n "$PUBLIC_PORT" ]]; then
  LISTEN_LINE="listen ${PUBLIC_PORT};
    listen [::]:${PUBLIC_PORT};"
  NAME_LINE="server_name _;"
  PUBLIC_URL_PORT=":${PUBLIC_PORT}"
  say "Configuring nginx on port ${PUBLIC_PORT} (leaving port 80 to the existing site)"
else
  if [[ "$HAS_DEFAULT_SERVER" -eq 1 ]]; then
    LISTEN_LINE="listen 80;
    listen [::]:80;"
  else
    LISTEN_LINE="listen 80 default_server;
    listen [::]:80 default_server;"
  fi
  NAME_LINE="server_name _;"
  PUBLIC_URL_PORT=""
  say "Configuring nginx to serve the app on port 80"
fi

sudo tee /etc/nginx/sites-available/$SERVICE >/dev/null <<NGINX
server {
    $(printf "%b" "$LISTEN_LINE")
    ${NAME_LINE}

    add_header X-Content-Type-Options "nosniff" always;
    add_header Referrer-Policy "no-referrer" always;

    gzip on;
    gzip_types text/css application/javascript application/json image/svg+xml;
    gzip_min_length 512;

    location / {
        proxy_pass http://127.0.0.1:$PORT_INTERNAL;
        proxy_http_version 1.1;
        proxy_set_header Host              \$host;
        proxy_set_header X-Real-IP         \$remote_addr;
        proxy_set_header X-Forwarded-For   \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 60s;
    }
}
NGINX

sudo ln -sf /etc/nginx/sites-available/$SERVICE /etc/nginx/sites-enabled/$SERVICE

if ! sudo nginx -t 2>/dev/null; then
  warn "nginx rejected the new config; removing it and leaving your setup as it was:"
  sudo rm -f /etc/nginx/sites-enabled/$SERVICE
  sudo nginx -t
  die "Could not add the site without breaking nginx. Nothing was changed."
fi
sudo systemctl reload nginx

# ------------------------------------------------------------------ verify
say "Waiting for the app to answer"
ok=0
for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:$PORT_INTERNAL/healthz" >/dev/null 2>&1; then ok=1; break; fi
  sleep 2
done

if [[ "$ok" -ne 1 ]]; then
  warn "The app did not come up. Logs:"
  if [[ "$USE_DOCKER" -eq 1 ]]; then
    sudo docker compose logs --tail 40
  else
    sudo journalctl -u "$SERVICE" --no-pager -n 40
  fi
  die "Not healthy yet."
fi

IP=$(curl -fsS --max-time 5 https://checkip.amazonaws.com 2>/dev/null || echo "your-server-ip")
if [[ -n "${PUBLIC_URL_PORT:-}" ]]; then
  warn "Port ${PUBLIC_PORT} must also be opened in the Lightsail Networking tab."
fi
HEALTH=$(curl -fsS "http://127.0.0.1:$PORT_INTERNAL/healthz")

cat <<EOF

$(printf '\033[32m==> Running.\033[0m')

   Open:    http://${IP}${PUBLIC_URL_PORT}/
   Health:  ${HEALTH}
   Mode:    $([[ "$USE_DOCKER" -eq 1 ]] && echo "Docker" || echo "virtualenv + systemd")

Next:
  * Add your ODPT token when it arrives:
      nano ${APP_DIR}/.env          # set ODPT_KEY=...
      sudo bash ${APP_DIR}/deploy/bootstrap.sh
  * Check what is live vs modelled:
      curl -s http://127.0.0.1:${PORT_INTERNAL}/api/status | head -c 400

Note: voice input needs HTTPS, so on a bare IP the microphone button is hidden.
Everything else works. Add a domain and run certbot to turn it on.
EOF
