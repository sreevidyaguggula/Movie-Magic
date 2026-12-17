#!/usr/bin/env bash
# Automated Ubuntu LTS setup script for Movie Magic on Amazon EC2.
# Run on the EC2 instance from inside /home/ubuntu/MovieMagic after attaching MovieMagicEC2Role.

set -euo pipefail

APP_DIR="/home/ubuntu/MovieMagic"
cd "$APP_DIR"

echo "[1/6] Installing Ubuntu packages..."
sudo apt-get update -y
sudo apt-get install -y python3 python3-pip python3-venv nginx

echo "[2/6] Setting up Python virtual environment..."
python3 -m venv "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install --upgrade pip
"$APP_DIR/venv/bin/pip" install -r "$APP_DIR/requirements.txt"

if [ ! -f "$APP_DIR/.env" ]; then
  echo "[3/6] Creating .env from .env.example (please edit SNS_TOPIC_ARN & FLASK_SECRET_KEY)..."
  cp "$APP_DIR/.env.example" "$APP_DIR/.env"
  SECRET=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
  sed -i "s|YOUR_SECRET_KEY|$SECRET|g" "$APP_DIR/.env"
  echo "ALLOW_HTTP_SESSION=true" >> "$APP_DIR/.env"
else
  echo "[3/6] Using existing .env"
fi

echo "[4/6] Configuring Gunicorn systemd service..."
sudo cp "$APP_DIR/deployment/movie-magic.service" /etc/systemd/system/movie-magic.service
sudo systemctl daemon-reload
sudo systemctl enable movie-magic
sudo systemctl restart movie-magic

echo "[5/6] Configuring Nginx reverse proxy..."
PUBLIC_IP=$(curl -s http://169.254.169.254/latest/meta-data/public-ipv4 || echo "_")
sudo cp "$APP_DIR/deployment/nginx.conf" /etc/nginx/sites-available/movie-magic
sudo sed -i "s|YOUR_EC2_PUBLIC_IP_OR_DOMAIN|$PUBLIC_IP|g" /etc/nginx/sites-available/movie-magic
sudo ln -sf /etc/nginx/sites-available/movie-magic /etc/nginx/sites-enabled/movie-magic
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl restart nginx

echo "[6/6] Verifying local health endpoint..."
sleep 2
curl -fsS http://127.0.0.1/health
echo ""
echo "Movie Magic deployed! Visit: http://$PUBLIC_IP"
