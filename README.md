# 🌬️ Air Monitor (Raspberry Pi + BME680/BME280 + SDS011)

A real-time air quality monitoring system built on a Raspberry Pi using:
- **BME680 + Bosch BSEC** → IAQ, VOC, CO₂ equivalent (recommended)
- **BME280 (fallback)** → temperature, humidity, pressure only
- **SDS011** → PM2.5 / PM10
- **Flask backend + dashboard**
- **Chromium kiosk UI**
- **Tailscale** for remote access

---

## 📦 Hardware

- Raspberry Pi 4B
- BME680 **or** BME280 (I2C, typically `0x76` or `0x77`)
- SDS011 (USB → CH340)
- 5" HDMI touchscreen (800x480)

---

## ⚠️ SENSOR MODES

### Recommended (Full Air Quality)
- BME680 + BSEC
- Provides IAQ, VOC, CO₂e

### Basic Mode
- BME280
- Provides temp, humidity, pressure only

---

## 🚀 QUICK START

git clone <github.com/eaegeea/airqualitymonitor>
cd air-monitor

python3 -m venv venv
source venv/bin/activate

pip install -r requirements.txt
python init_db.py
python app.py

Access:
http://<pi-ip>:5000

---

## 🔌 ENABLE I2C

sudo raspi-config

Enable:
Interface Options → I2C → Yes

Verify:

sudo apt install -y i2c-tools
i2cdetect -y 1

Expected:
0x76 or 0x77

---

# 🌡️ BME280 INSTALL (Simple Mode)

pip install adafruit-circuitpython-bme280

Example Python usage:

import board
import busio
import adafruit_bme280

i2c = busio.I2C(board.SCL, board.SDA)
sensor = adafruit_bme280.Adafruit_BME280_I2C(i2c)

print(sensor.temperature, sensor.humidity, sensor.pressure)

---

# 🧠 BME680 + BSEC INSTALL (REQUIRED FOR IAQ)

## 1. Install dependencies

sudo apt update
sudo apt install -y build-essential python3-dev cmake

---

## 2. Download BSEC (from Bosch)

Download:
bsec2-6-1-0_generic_release.zip
# install BSEC manually
https://www.bosch-sensortec.com/en/software-tools/software-downloads.html?downloadId=bsec2610

Extract:

unzip bsec2-6-1-0_generic_release.zip

---

## 3. Install Python wrapper

cd ~/air-monitor/bme68x-python-library-bsec2.6.1.0
source ~/air-monitor/venv/bin/activate

python setup.py build
python setup.py install

If permission error:
sudo python setup.py install

---

## 4. Verify BSEC works

python bsec2-6-1-0_generic_release/examples/forced_mode.py

Expected output:
INITIALIZED BME68X
INITIALIZED BSEC
BSEC VERSION: 2.6.1.0

---

## 5. IMPORTANT: Correct API usage

WRONG:
bme.get_data()

CORRECT:
bme.get_bsec_data()

---

## 6. Handle empty data

data = sensor.get_bsec_data()
if data is None or data == {}:
    time.sleep(0.1)
    return None

---

## 7. Warmup behavior

- First 5–20 minutes = unstable
- Accuracy levels:
  0 → initializing
  1–2 → calibrating
  3 → fully calibrated

---

# 🌫️ SDS011 SETUP

## Create stable device path

sudo nano /etc/udev/rules.d/99-sds011.rules

Add:

SUBSYSTEM=="tty", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="7523", SYMLINK+="sds011", MODE="0666"

Apply:

sudo udevadm control --reload-rules
sudo udevadm trigger

Verify:

ls -l /dev/sds011

---

## ⚠️ SDS011 STABILITY (CRITICAL)

If you see:

device descriptor read/64, error -32
USB disconnect

👉 This is NOT a code issue — it is hardware instability.

Common causes:
- Loose USB cable
- Moving the sensor
- Power instability
- Cheap cable

Fixes:
- Replace USB cable
- Secure connection
- Use powered USB hub
- Ensure stable Pi power supply

---

# 🗄️ DATABASE

Initialize:

python init_db.py

Schema:

CREATE TABLE readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    iaq REAL,
    iaq_accuracy INTEGER,
    voc REAL,
    co2 REAL,
    pm25 REAL,
    pm10 REAL,
    temperature REAL,
    humidity REAL,
    pressure REAL
);

---

# 🧪 RUN BACKEND

cd ~/air-monitor
source venv/bin/activate
python app.py

Access:
http://<pi-ip>:5000

---

# 📺 KIOSK MODE

DISPLAY=:0 XAUTHORITY=/home/airquality/.Xauthority chromium \
--kiosk http://localhost:5000 \
--no-first-run \
--disable-infobars \
--window-size=800,480

---

# ⚙️ SYSTEMD SERVICES

Enable backend:

sudo systemctl daemon-reexec
sudo systemctl daemon-reload
sudo systemctl enable air-monitor
sudo systemctl start air-monitor

Enable kiosk:

sudo systemctl enable air-kiosk
sudo systemctl start air-kiosk

---

# 🌐 TAILSCALE

Install:

curl -fsSL https://tailscale.com/install.sh | sh

Login:

sudo tailscale up --hostname airquality

Access remotely:

http://<tailscale-ip>:5000

---

# 🧰 TROUBLESHOOTING

## SDS011 no data

dmesg | tail -50

If reconnect loop → hardware issue

---

## BME680 returns None

- Wait for warmup
- Use retry loop
- Ensure get_bsec_data() is used

---

## Port already in use

pkill -f app.py
sudo systemctl restart air-monitor

---

## Screen turns off

DISPLAY=:0 XAUTHORITY=/home/airquality/.Xauthority xset s off
DISPLAY=:0 XAUTHORITY=/home/airquality/.Xauthority xset -dpms
DISPLAY=:0 XAUTHORITY=/home/airquality/.Xauthority xset s noblank

---

# 📊 API

GET /api/latest
GET /api/history/<metric>/<minutes>

Example:
/api/history/pm25/15

---

# 🧠 SUMMARY

- BME680 + BSEC = accurate, smart, requires warmup
- BME280 = simple fallback
- SDS011 = accurate but sensitive to USB stability
- Most failures are hardware/power related, not software

---

###QUICK SETUP!

## Quick Setup

```bash
git clone https://github.com/YOUR_USERNAME/air-monitor.git
cd air-monitor

chmod +x install.sh install-services.sh

./install.sh
sudo tailscale up   # login required

./install-services.sh

---

## ⚠️ What about BSEC?

This is the only annoying part:
Download BSEC 2.6 from Bosch:

https://www.bosch-sensortec.com/software-tools/software/bsec/

Extract into:

air-monitor/bsec/

Ensure the library path matches what app.py expects.