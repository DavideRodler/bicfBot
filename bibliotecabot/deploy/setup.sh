#!/usr/bin/env bash
set -euo pipefail

APP_USER=bibliotecabot
APP_DIR=/opt/bibliotecabot

if ! id "$APP_USER" >/dev/null 2>&1; then
  sudo useradd --system --home "$APP_DIR" --shell /usr/sbin/nologin "$APP_USER"
fi

sudo mkdir -p "$APP_DIR"
sudo rsync -a --delete --exclude venv --exclude .env ./ "$APP_DIR"/
sudo python3 -m venv "$APP_DIR/venv"
sudo "$APP_DIR/venv/bin/pip" install -r "$APP_DIR/requirements.txt"

if [ ! -f "$APP_DIR/.env" ]; then
  sudo cp "$APP_DIR/deploy/.env.example" "$APP_DIR/.env"
  echo "Created $APP_DIR/.env. Fill it before starting the service."
fi

sudo cp "$APP_DIR/deploy/bibliotecabot.service" /etc/systemd/system/bibliotecabot.service
sudo systemctl daemon-reload
sudo systemctl enable bibliotecabot.service
sudo chown -R "$APP_USER:$APP_USER" "$APP_DIR"

echo "Run: sudo systemctl start bibliotecabot.service"

