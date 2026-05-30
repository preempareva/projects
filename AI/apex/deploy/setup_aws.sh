#!/usr/bin/env bash
# ── Apex AWS Ubuntu Setup Script ─────────────────────────────────────────────
# Run ONCE on a fresh Ubuntu 22.04 EC2 instance as the ubuntu user:
#   bash setup_aws.sh
#
# What it does:
#   1. Updates system packages
#   2. Installs Python 3.11, pip, Redis, Nginx
#   3. Creates a Python virtualenv and installs requirements
#   4. Installs the apex.service systemd unit
#   5. Enables and starts everything
#
# After running:
#   - Edit /opt/apex/.env with your real secrets
#   - sudo systemctl restart apex
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

APEX_USER="${APEX_USER:-ubuntu}"
APEX_DIR="${APEX_DIR:-/opt/apex}"
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"   # the apex/ folder on this machine

echo "=== [1/6] Updating packages ==="
sudo apt-get update -y
sudo apt-get upgrade -y

echo "=== [2/6] Installing system dependencies ==="
sudo apt-get install -y \
  python3.11 python3.11-venv python3-pip \
  redis-server \
  nginx \
  libgomp1 \
  tesseract-ocr \
  poppler-utils \
  git curl unzip

echo "=== [3/6] Copying app to $APEX_DIR ==="
sudo mkdir -p "$APEX_DIR"
sudo rsync -a --exclude='venv' --exclude='__pycache__' --exclude='*.pyc' \
  "$REPO_DIR/" "$APEX_DIR/"
sudo chown -R "$APEX_USER:$APEX_USER" "$APEX_DIR"

echo "=== [4/6] Creating virtualenv and installing Python packages ==="
cd "$APEX_DIR"
python3.11 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
deactivate

echo "=== [5/6] Installing systemd service ==="
sudo cp "$APEX_DIR/deploy/apex.service" /etc/systemd/system/apex.service
sudo sed -i "s|__APEX_DIR__|$APEX_DIR|g" /etc/systemd/system/apex.service
sudo sed -i "s|__APEX_USER__|$APEX_USER|g" /etc/systemd/system/apex.service
sudo systemctl daemon-reload
sudo systemctl enable redis-server
sudo systemctl start redis-server
sudo systemctl enable apex
sudo systemctl start apex

echo "=== [6/6] Configuring Nginx ==="
sudo cp "$APEX_DIR/deploy/nginx.conf" /etc/nginx/sites-available/apex
sudo ln -sf /etc/nginx/sites-available/apex /etc/nginx/sites-enabled/apex
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx

echo ""
echo "✅ Setup complete!"
echo ""
echo "NEXT STEPS:"
echo "  1. Edit secrets:    sudo nano $APEX_DIR/.env"
echo "  2. Set APP_BASE_URL in .env to your server's public IP or domain"
echo "  3. For Gmail SMTP:  set SMTP_HOST=smtp.gmail.com SMTP_USER= SMTP_PASS=<app-password>"
echo "  4. Restart app:     sudo systemctl restart apex"
echo "  5. Check logs:      sudo journalctl -u apex -f"
echo ""
echo "App is running on http://$(curl -s ifconfig.me 2>/dev/null || echo '<your-ec2-ip>')"
