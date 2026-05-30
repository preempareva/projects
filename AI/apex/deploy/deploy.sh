#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════════════════════
#  APEX — Single-File AWS Deployment Script
#  Run on a fresh Ubuntu 22.04 EC2 instance:
#
#    bash deploy.sh
#
#  The script will ask for your secrets interactively (or read from environment
#  variables if you export them before running).  Everything else is automated.
# ══════════════════════════════════════════════════════════════════════════════
set -euo pipefail

# ── Colour helpers ─────────────────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'; NC='\033[0m'
ok()  { echo -e "${GREEN}✔  $*${NC}"; }
info(){ echo -e "${CYAN}▸  $*${NC}"; }
warn(){ echo -e "${YELLOW}⚠  $*${NC}"; }
die() { echo -e "${RED}✖  $*${NC}"; exit 1; }

# ── Config ─────────────────────────────────────────────────────────────────────
APEX_DIR="${APEX_DIR:-/opt/apex}"
APEX_USER="${APEX_USER:-ubuntu}"
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"   # the apex/ folder on this machine
PORT="${PORT:-5000}"
WORKERS="${WORKERS:-4}"

# ── Prompt helper (reads env var if already set, else asks interactively) ──────
ask() {
  local var="$1" prompt="$2" default="${3:-}"
  if [ -n "${!var:-}" ]; then
    echo -e "${CYAN}  $var${NC} = (already set)"
    return
  fi
  if [ -n "$default" ]; then
    read -rp "  $prompt [$default]: " val
    eval "$var='${val:-$default}'"
  else
    read -rsp "  $prompt: " val; echo
    eval "$var='$val'"
  fi
}

# ══════════════════════════════════════════════════════════════════════════════
echo ""
echo -e "${CYAN}╔════════════════════════════════════════╗${NC}"
echo -e "${CYAN}║   APEX — AWS Deployment Setup          ║${NC}"
echo -e "${CYAN}╚════════════════════════════════════════╝${NC}"
echo ""
info "Collecting configuration (press Enter to accept defaults)..."
echo ""

ask FLASK_SECRET_KEY  "Flask secret key (leave blank to auto-generate)" ""
ask HANA_HOST         "SAP HANA host IP"                                 "192.168.100.70"
ask HANA_PORT         "SAP HANA port"                                    "30215"
ask HANA_USER         "SAP HANA user"                                    "sapabap1"
ask HANA_PASSWORD     "SAP HANA password"                                ""
ask SMTP_HOST         "SMTP host"                                        "smtp.gmail.com"
ask SMTP_PORT         "SMTP port"                                        "587"
ask SMTP_FROM         "SMTP from address"                                ""
ask SMTP_USER         "SMTP user"                                        ""
ask SMTP_PASS         "SMTP password / app-password"                     ""
ask ANTHROPIC_API_KEY "Anthropic API key"                                ""
ask GROQ_API_KEY      "Groq API key (PDF extractor)"                     ""
ask DIGEST_RECIPIENTS "Daily digest recipients (comma-separated)"        "admin@rptechindia.com"
ask ALERT_EMAIL       "Inventory alert email"                            "admin@rptechindia.com"

# Auto-detect public IP for APP_BASE_URL
PUBLIC_IP=$(curl -s --connect-timeout 5 ifconfig.me 2>/dev/null || echo "")
APP_BASE_URL_DEFAULT="http://${PUBLIC_IP:-YOUR_EC2_PUBLIC_IP}"
ask APP_BASE_URL "App base URL (used in emails)" "$APP_BASE_URL_DEFAULT"

# Auto-generate Flask secret key if blank
if [ -z "${FLASK_SECRET_KEY:-}" ]; then
  FLASK_SECRET_KEY=$(python3 -c "import secrets; print(secrets.token_hex(32))" 2>/dev/null \
                     || openssl rand -hex 32)
fi

echo ""
info "Starting deployment..."
echo ""

# ══════════════════════════════════════════════════════════════════════════════
# [1] System packages
# ══════════════════════════════════════════════════════════════════════════════
info "[1/7] Updating system packages..."
sudo apt-get update -y -q
sudo apt-get upgrade -y -q
sudo apt-get install -y -q \
  python3.11 python3.11-venv python3-pip \
  redis-server \
  nginx \
  libgomp1 \
  tesseract-ocr \
  poppler-utils \
  git curl unzip
ok "System packages installed."

# ══════════════════════════════════════════════════════════════════════════════
# [2] Copy app
# ══════════════════════════════════════════════════════════════════════════════
info "[2/7] Copying app to $APEX_DIR..."
sudo mkdir -p "$APEX_DIR"
sudo rsync -a --delete \
  --exclude='venv' \
  --exclude='__pycache__' \
  --exclude='*.pyc' \
  --exclude='.env' \
  --exclude='data/rbac.db' \
  --exclude='data/*.duckdb' \
  --exclude='ml_models' \
  "$REPO_DIR/" "$APEX_DIR/"
sudo chown -R "$APEX_USER:$APEX_USER" "$APEX_DIR"
ok "App files synced to $APEX_DIR."

# ══════════════════════════════════════════════════════════════════════════════
# [3] Python virtualenv
# ══════════════════════════════════════════════════════════════════════════════
info "[3/7] Creating virtualenv and installing Python packages..."
cd "$APEX_DIR"
python3.11 -m venv venv
"$APEX_DIR/venv/bin/pip" install --upgrade pip -q
"$APEX_DIR/venv/bin/pip" install -r requirements.txt -q
ok "Python packages installed."

# ══════════════════════════════════════════════════════════════════════════════
# [4] Write .env file
# ══════════════════════════════════════════════════════════════════════════════
info "[4/7] Writing $APEX_DIR/.env..."
sudo tee "$APEX_DIR/.env" > /dev/null << ENVEOF
# ── Apex .env — generated by deploy.sh on $(date -u '+%Y-%m-%d %H:%M UTC') ──

# Flask
FLASK_SECRET_KEY=${FLASK_SECRET_KEY}
FLASK_ENV=production
DEBUG=false

# Redis
REDIS_HOST=127.0.0.1
REDIS_PORT=6379
REDIS_DB=0
REDIS_EXPIRY=3600

# SAP HANA
HANA_HOST=${HANA_HOST}
HANA_PORT=${HANA_PORT}
HANA_USER=${HANA_USER}
HANA_PASSWORD=${HANA_PASSWORD}
SAP_VERIFY_TLS=false
REAL_SAP=true

# SMTP
SMTP_HOST=${SMTP_HOST}
SMTP_PORT=${SMTP_PORT}
SMTP_FROM=${SMTP_FROM}
SMTP_USER=${SMTP_USER}
SMTP_PASS=${SMTP_PASS}

# App URL (used in set-password emails)
APP_BASE_URL=${APP_BASE_URL}

# AI APIs
ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY}
GROQ_API_KEY=${GROQ_API_KEY}

# Daily digest
DIGEST_RECIPIENTS=${DIGEST_RECIPIENTS}
DIGEST_TENANT_ID=default

# JBL Tracker
JBL_TRACKER_PATH=${APEX_DIR}/data/JBL_TRACKER.xlsx

# Inventory alerts
ALERT_EMAIL=${ALERT_EMAIL}

# Gunicorn
PORT=${PORT}
WORKERS=${WORKERS}
ENVEOF
sudo chmod 600 "$APEX_DIR/.env"
sudo chown "$APEX_USER:$APEX_USER" "$APEX_DIR/.env"
ok ".env written."

# ══════════════════════════════════════════════════════════════════════════════
# [5] systemd service
# ══════════════════════════════════════════════════════════════════════════════
info "[5/7] Installing systemd service..."
sudo tee /etc/systemd/system/apex.service > /dev/null << SVCEOF
[Unit]
Description=Apex Sales Intelligence (Gunicorn)
After=network.target redis-server.service
Requires=redis-server.service

[Service]
Type=exec
User=${APEX_USER}
Group=${APEX_USER}
WorkingDirectory=${APEX_DIR}
Environment="PATH=${APEX_DIR}/venv/bin"
EnvironmentFile=${APEX_DIR}/.env

ExecStart=${APEX_DIR}/venv/bin/gunicorn app:app \\
    --bind 127.0.0.1:${PORT} \\
    --workers ${WORKERS} \\
    --worker-class gevent \\
    --timeout 120 \\
    --keep-alive 5 \\
    --log-level info \\
    --access-logfile - \\
    --error-logfile -

Restart=on-failure
RestartSec=5
StandardOutput=journal
StandardError=journal
SyslogIdentifier=apex

NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
SVCEOF
sudo systemctl daemon-reload
sudo systemctl enable redis-server
sudo systemctl start redis-server
sudo systemctl enable apex
sudo systemctl restart apex
ok "apex.service installed and started."

# ══════════════════════════════════════════════════════════════════════════════
# [6] Nginx
# ══════════════════════════════════════════════════════════════════════════════
info "[6/7] Configuring Nginx..."
sudo tee /etc/nginx/sites-available/apex > /dev/null << NGXEOF
server {
    listen 80;
    server_name _;

    client_max_body_size 32M;

    location / {
        proxy_pass         http://127.0.0.1:${PORT};
        proxy_http_version 1.1;
        proxy_set_header   Host              \$host;
        proxy_set_header   X-Real-IP         \$remote_addr;
        proxy_set_header   X-Forwarded-For   \$proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto \$scheme;
        proxy_read_timeout 120s;
        proxy_send_timeout 120s;
    }

    location /static/ {
        alias ${APEX_DIR}/static/;
        expires 7d;
        add_header Cache-Control "public, immutable";
    }

    location /health {
        proxy_pass http://127.0.0.1:${PORT}/health;
        access_log off;
    }
}
NGXEOF
sudo ln -sf /etc/nginx/sites-available/apex /etc/nginx/sites-enabled/apex
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
ok "Nginx configured."

# ══════════════════════════════════════════════════════════════════════════════
# [7] Health check
# ══════════════════════════════════════════════════════════════════════════════
info "[7/7] Waiting for app to start..."
for i in {1..12}; do
  if curl -sf "http://127.0.0.1:${PORT}/health" > /dev/null 2>&1; then
    ok "App is healthy!"; break
  fi
  [ $i -eq 12 ] && warn "App did not respond in 60s — check: sudo journalctl -u apex -n 50" || sleep 5
done

# ══════════════════════════════════════════════════════════════════════════════
echo ""
echo -e "${GREEN}╔════════════════════════════════════════╗${NC}"
echo -e "${GREEN}║   ✅  APEX is live!                    ║${NC}"
echo -e "${GREEN}╚════════════════════════════════════════╝${NC}"
echo ""
echo -e "  ${CYAN}URL         ${NC} http://${PUBLIC_IP:-$(curl -s ifconfig.me)}"
echo -e "  ${CYAN}App dir     ${NC} $APEX_DIR"
echo -e "  ${CYAN}Env file    ${NC} $APEX_DIR/.env"
echo -e "  ${CYAN}Logs        ${NC} sudo journalctl -u apex -f"
echo -e "  ${CYAN}Restart     ${NC} sudo systemctl restart apex"
echo -e "  ${CYAN}Update app  ${NC} bash $0   (re-run anytime to sync + restart)"
echo ""
warn "Upload JBL Tracker Excel to: ${APEX_DIR}/data/JBL_TRACKER.xlsx"
warn "Then restart:                 sudo systemctl restart apex"
echo ""
