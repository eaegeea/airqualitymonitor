#!/bin/bash
set -e

PROJECT_DIR="/home/airquality/air-monitor"

sudo apt update
sudo apt install -y \
  git \
  python3-venv \
  python3-pip \
  python3-dev \
  build-essential \
  cmake \
  unzip \
  wget \
  i2c-tools \
  sqlite3 \
  chromium \
  unclutter \
  tailscale

sudo raspi-config nonint do_i2c 0 || true
sudo usermod -aG i2c,dialout airquality

cd "$PROJECT_DIR"

python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip setuptools wheel
pip install -r requirements.txt
echo "Installing Tailscale..."
curl -fsSL https://tailscale.com/install.sh | sh

echo "Install complete."
echo "NOTE: BSEC must be installed manually due to Bosch licensing."