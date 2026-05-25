#!/usr/bin/env bash
set -euo pipefail

APP_DIR=/opt/bibliotecabot

sudo rsync -a --delete --exclude venv --exclude .env ./ "$APP_DIR"/
sudo "$APP_DIR/venv/bin/pip" install -r "$APP_DIR/requirements.txt"
sudo systemctl restart bibliotecabot.service
sudo systemctl status bibliotecabot.service --no-pager

