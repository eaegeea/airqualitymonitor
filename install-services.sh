#!/bin/bash
set -e

echo "Installing systemd services..."

sudo cp systemd/air-monitor.service /etc/systemd/system/
sudo cp systemd/air-kiosk.service /etc/systemd/system/

sudo systemctl daemon-reload

sudo systemctl enable air-monitor
sudo systemctl enable air-kiosk

echo "Starting services..."
sudo systemctl start air-monitor
sudo systemctl start air-kiosk

echo "Done."