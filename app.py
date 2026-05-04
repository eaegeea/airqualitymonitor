import time
import glob
import serial
import sqlite3
import threading
from datetime import datetime

from flask import Flask, jsonify, render_template_string

from bme68x import BME68X
import bme68xConstants as cst
import bsecConstants as bsec


DB_PATH = "/home/airquality/air-monitor/db.sqlite"

app = Flask(__name__)

latest = {
    "status": "starting",
    "message": "Initializing sensors"
}


# -------------------------
# Database
# -------------------------

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS readings (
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
        )
    """)

# ✅ Ensure new columns exist (safe migrations)
    columns = [row[1] for row in c.execute("PRAGMA table_info(readings)")]

    if "co2" not in columns:
        c.execute("ALTER TABLE readings ADD COLUMN co2 REAL")

    if "voc" not in columns:
        c.execute("ALTER TABLE readings ADD COLUMN voc REAL")

    if "pm25" not in columns:
        c.execute("ALTER TABLE readings ADD COLUMN pm25 REAL")

    if "pm10" not in columns:
        c.execute("ALTER TABLE readings ADD COLUMN pm10 REAL")

    conn.commit()
    conn.close()


def insert_reading(d):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        INSERT INTO readings
        (timestamp, iaq, iaq_accuracy, voc, co2, pm25, pm10, temperature, humidity, pressure)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        datetime.now().isoformat(timespec="seconds"),
        d.get("iaq"),
        d.get("iaq_accuracy"),
        d.get("voc"),
        d.get("co2"),
        d.get("pm25"),
        d.get("pm10"),
        d.get("temperature"),
        d.get("humidity"),
        d.get("pressure"),
    ))
    conn.commit()
    conn.close()


# -------------------------
# Status helpers
# -------------------------

def pm25_status(v):
    if v is None:
        return "No Data"
    if v <= 9:
        return "Good"
    if v <= 35.4:
        return "Moderate"
    if v <= 55.4:
        return "Sensitive"
    return "Poor"


def pm10_status(v):
    if v is None:
        return "No Data"
    if v <= 54:
        return "Good"
    if v <= 154:
        return "Moderate"
    if v <= 254:
        return "Sensitive"
    return "Poor"


def iaq_status(v):
    if v is None:
        return "No Data"
    if v <= 50:
        return "Good"
    if v <= 100:
        return "Moderate"
    if v <= 150:
        return "Sensitive"
    return "Poor"


def voc_status(v):
    if v is None:
        return "No Data"
    # BSEC breath VOC equivalent is modeled, not lab-grade TVOC.
    if v <= 0.5:
        return "Good"
    if v <= 1.0:
        return "Moderate"
    return "Poor"


def overall_status(d):
    order = {
        "Good": 0,
        "Moderate": 1,
        "Sensitive": 2,
        "Poor": 3,
        "No Data": 0
    }
    statuses = [
        d.get("iaq_status", "No Data"),
        d.get("voc_status", "No Data"),
        d.get("pm25_status", "No Data"),
        d.get("pm10_status", "No Data")
    ]
    return max(statuses, key=lambda x: order.get(x, 0))


# -------------------------
# SDS011
# -------------------------

def find_sds011():
    ports = (
        glob.glob("/dev/sds011") +
        glob.glob("/dev/ttyUSB*") +
        glob.glob("/dev/ttyACM*")
    )
    return ports[0] if ports else None

sds = None


def init_sds011():
    global sds
    port = find_sds011()
    if port:
        sds = serial.Serial(port, 9600, timeout=1)
        print(f"SDS011 connected on {port}", flush=True)
        wake_sds011()
    else:
        print("SDS011 not found", flush=True)

def wake_sds011():
    if not sds:
        return

    try:
        # SDS011 wake command
        cmd = bytes([0xAA, 0xB4, 0x06, 0x01, 0x01, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0xFF, 0xFF, 0x05, 0xAB])
        sds.write(cmd)
        sds.flush()
        sds.reset_input_buffer()
        print("SDS011 wake command sent", flush=True)
    except Exception as e:
        print(f"SDS011 WAKE ERROR: {e}", flush=True)

def read_sds011():
    global sds

    if not sds:
        init_sds011()
        return None, None

    try:
        deadline = time.time() + 1.0

        while time.time() < deadline:
            if sds.in_waiting >= 10:
                frame = sds.read(10)

                if len(frame) == 10 and frame[0] == 0xAA and frame[1] == 0xC0 and frame[9] == 0xAB:
                    checksum = sum(frame[2:8]) % 256
                    if checksum == frame[8]:
                        pm25 = (frame[3] * 256 + frame[2]) / 10.0
                        pm10 = (frame[5] * 256 + frame[4]) / 10.0
                        return round(pm25, 1), round(pm10, 1)

            time.sleep(0.05)

        return None, None

    except Exception as e:
        print(f"SDS011 ERROR: {e}", flush=True)

        try:
            if sds:
                sds.close()
        except:
            pass

        sds = None
        time.sleep(1)
        init_sds011()

        return None, None

# -------------------------
# BSEC
# -------------------------

bme = None


def init_bsec():
    global bme
    bme = BME68X(cst.BME68X_I2C_ADDR_HIGH, 1)
    bme.set_sample_rate(bsec.BSEC_SAMPLE_RATE_LP)
    print("BSEC initialized", flush=True)


def get_bsec_reading():
    data = bme.get_bsec_data()

    if data is None or data == {}:
        return None

    return {
        "iaq": round(data.get("iaq"), 1) if data.get("iaq") is not None else None,
        "iaq_accuracy": data.get("iaq_accuracy"),
        "voc": round(data.get("breath_voc_equivalent"), 3) if data.get("breath_voc_equivalent") is not None else None,
        "co2": round(data.get("co2_equivalent"), 1) if data.get("co2_equivalent") is not None else None,
	"temperature": round((data.get("temperature") * 9 / 5) + 32, 1) if data.get("temperature") is not None else None,
        "humidity": round(data.get("humidity"), 1) if data.get("humidity") is not None else None,
        "pressure": round(data.get("raw_pressure"), 1) if data.get("raw_pressure") is not None else None,
    }


# -------------------------
# Main sensor loop
# -------------------------

def sensor_loop():
    global latest

    init_db()
    init_sds011()
    init_bsec()

    while True:
        try:
            bsec_data = get_bsec_reading()

            if not bsec_data:
                latest = {
                    "status": "warming_up",
                    "message": "Waiting for BSEC data",
                    "time": datetime.now().strftime("%H:%M:%S")
                }
                time.sleep(0.1)
                continue

            pm25, pm10 = read_sds011()

            reading = {
                "status": "ok",
                "time": datetime.now().strftime("%H:%M:%S"),
                **bsec_data,
                "pm25": pm25,
                "pm10": pm10
            }

            reading["iaq_status"] = iaq_status(reading["iaq"])
            reading["voc_status"] = voc_status(reading["voc"])
            reading["pm25_status"] = pm25_status(reading["pm25"])
            reading["pm10_status"] = pm10_status(reading["pm10"])
            reading["overall"] = overall_status(reading)

            latest = reading
            insert_reading(reading)

            time.sleep(3)

        except Exception as e:
            latest = {
                "status": "error",
                "error": str(e),
                "time": datetime.now().strftime("%H:%M:%S")
            }
            print(f"MAIN LOOP ERROR: {e}", flush=True)
            time.sleep(1)


# -------------------------
# Routes
# -------------------------

@app.route("/api/latest")
def api_latest():
    return jsonify(latest)


@app.route("/api/history/<metric>/<int:minutes>")
def api_history(metric, minutes):
    allowed = {
        "iaq", "voc", "co2", "pm25", "pm10",
        "temperature", "humidity", "pressure"
    }

    if metric not in allowed:
        return jsonify({"error": "invalid metric"}), 400

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(f"""
        SELECT timestamp, {metric}
        FROM readings
        WHERE timestamp >= datetime('now', ?)
        AND {metric} IS NOT NULL
        ORDER BY timestamp ASC
    """, (f"-{minutes} minutes",))

    rows = [{"t": r[0], "v": r[1]} for r in c.fetchall()]
    conn.close()
    return jsonify(rows)

HTML = """
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=800, initial-scale=1, maximum-scale=1, user-scalable=no">
<title>Air Quality</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
<style>
* { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
body {
  margin: 0;
  background: #06101f;
  color: #f8fafc;
  font-family: Arial, Helvetica, sans-serif;
  overflow: hidden;
  touch-action: manipulation;
}
.screen {
  width: 800px;
  height: 480px;
  padding: 14px 18px;
}
.top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  height: 62px;
}
h1 {
  margin: 0;
  font-size: 32px;
  line-height: 1;
}
.sub {
  color: #94a3b8;
  font-size: 14px;
  margin-top: 6px;
}
.overall {
  padding: 12px 20px;
  border-radius: 999px;
  font-weight: 900;
  font-size: 22px;
  min-width: 150px;
  text-align: center;
}
.gauge-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
  margin-top: 10px;
}
.gauge-card {
  height: 160px;
  background: #0d1b31;
  border: 1px solid #1d416b;
  border-radius: 22px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  touch-action: manipulation;
}
.gauge-card:active {
  transform: scale(0.97);
}
.gauge {
  width: 102px;
  height: 102px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  background: conic-gradient(#64748b 0deg, #1e293b 0deg);
}
.gauge-inner {
  width: 76px;
  height: 76px;
  border-radius: 50%;
  background: #0d1b31;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}
.gauge-value {
  font-size: 23px;
  font-weight: 900;
  line-height: 1;
}
.gauge-unit {
  font-size: 10px;
  color: #94a3b8;
  margin-top: 4px;
}
.gauge-label {
  margin-top: 8px;
  color: #cbd5e1;
  font-size: 15px;
  font-weight: 800;
}
.gauge-status {
  margin-top: 3px;
  font-size: 12px;
  font-weight: 800;
}
.footer {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin-top: 12px;
}
.info {
  height: 72px;
  background: #0a1729;
  border-radius: 16px;
  padding: 10px 12px;
  color: #cbd5e1;
  font-size: 13px;
  line-height: 1.25;
}
.good { background-color: #16a34a; }
.moderate { background-color: #ca8a04; }
.sensitive { background-color: #ea580c; }
.poor { background-color: #dc2626; }
.nodata { background-color: #475569; }

.modal {
  display: none;
  position: fixed;
  inset: 0;
  z-index: 50;
  background: #06101f;
  padding: 14px 18px;
}
.modal-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.modal-title {
  font-size: 30px;
  font-weight: 900;
}
.back {
  background: #1e293b;
  color: white;
  border: 0;
  border-radius: 14px;
  padding: 12px 18px;
  font-size: 20px;
  font-weight: 900;
}
.range-buttons {
  display: flex;
  gap: 7px;
  margin: 12px 0;
}
.range-buttons button {
  flex: 1;
  background: #0d1b31;
  color: white;
  border: 1px solid #284a73;
  border-radius: 12px;
  padding: 10px 0;
  font-size: 15px;
  font-weight: 800;
}
.range-buttons button.active {
  background: #2563eb;
}
.chart-box {
  height: 342px;
}
canvas {
  background: #0a1729;
  border-radius: 18px;
  padding: 12px;
}
</style>
</head>

<body>
<div class="screen">
  <div class="top">
    <div>
      <h1>Air Quality</h1>
      <div class="sub" id="time">Starting...</div>
    </div>
    <div class="overall nodata" id="overall">Starting</div>
  </div>

  <div class="gauge-grid">
    <div class="gauge-card" onclick="openChart('iaq','IAQ')">
      <div class="gauge" id="iaqGauge"><div class="gauge-inner"><div class="gauge-value" id="iaq">--</div><div class="gauge-unit">IAQ</div></div></div>
      <div class="gauge-label">IAQ</div>
      <div class="gauge-status" id="iaqStatus">--</div>
    </div>

    <div class="gauge-card" onclick="openChart('voc','VOC')">
      <div class="gauge" id="vocGauge"><div class="gauge-inner"><div class="gauge-value" id="voc">--</div><div class="gauge-unit">VOCe</div></div></div>
      <div class="gauge-label">VOC</div>
      <div class="gauge-status" id="vocStatus">--</div>
    </div>

    <div class="gauge-card" onclick="openChart('pm25','PM2.5')">
      <div class="gauge" id="pm25Gauge"><div class="gauge-inner"><div class="gauge-value" id="pm25">--</div><div class="gauge-unit">µg/m³</div></div></div>
      <div class="gauge-label">PM2.5</div>
      <div class="gauge-status" id="pm25Status">--</div>
    </div>

    <div class="gauge-card" onclick="openChart('pm10','PM10')">
      <div class="gauge" id="pm10Gauge"><div class="gauge-inner"><div class="gauge-value" id="pm10">--</div><div class="gauge-unit">µg/m³</div></div></div>
      <div class="gauge-label">PM10</div>
      <div class="gauge-status" id="pm10Status">--</div>
    </div>

    <div class="gauge-card" onclick="openChart('co2','CO2e')">
      <div class="gauge" id="co2Gauge"><div class="gauge-inner"><div class="gauge-value" id="co2">--</div><div class="gauge-unit">ppm</div></div></div>
      <div class="gauge-label">CO2e</div>
      <div class="gauge-status">BSEC</div>
    </div>

    <div class="gauge-card" onclick="openChart('temperature','Temperature')">
      <div class="gauge" id="temperatureGauge">
        <div class="gauge-inner">
          <div class="gauge-value" id="temperature">--</div>
          <div class="gauge-unit">°F</div>
        </div>
      </div>
      <div class="gauge-label">Temp</div>
      <div class="gauge-status">BME680</div>
    </div>


    <div class="gauge-card" onclick="openChart('humidity','Humidity')">
      <div class="gauge" id="humidityGauge"><div class="gauge-inner"><div class="gauge-value" id="humidity">--</div><div class="gauge-unit">%</div></div></div>
      <div class="gauge-label">Humidity</div>
      <div class="gauge-status">BME680</div>
    </div>

    <div class="gauge-card" onclick="openChart('pressure','Pressure')">
      <div class="gauge" id="pressureGauge"><div class="gauge-inner"><div class="gauge-value" id="pressure">--</div><div class="gauge-unit">Pa</div></div></div>
      <div class="gauge-label">Pressure</div>
      <div class="gauge-status">Raw</div>
    </div>
  </div>

  <div class="footer">
    <div class="info">
      <b>VOC:</b> BSEC modeled breath VOC equivalent. Good ≤0.5, Moderate ≤1.0, Poor >1.0.
    </div>
    <div class="info">
      <b>Calibration:</b> IAQ accuracy <span id="accuracy">--</span>. Trust more once it reaches 2–3.
    </div>
  </div>
</div>

<div class="modal" id="modal">
  <div class="modal-top">
    <div class="modal-title" id="chartTitle">Metric</div>
    <button class="back" onclick="closeChart()">Back</button>
  </div>

  <div class="range-buttons" id="rangeButtons">
    <button onclick="setRange(5)">5m</button>
    <button onclick="setRange(15)">15m</button>
    <button onclick="setRange(30)">30m</button>
    <button onclick="setRange(60)">1h</button>
    <button onclick="setRange(360)">6h</button>
    <button onclick="setRange(720)">12h</button>
    <button onclick="setRange(1440)">24h</button>
  </div>

  <div class="chart-box">
    <canvas id="chart"></canvas>
  </div>
</div>

<script>
let currentMetric = "iaq";
let currentLabel = "IAQ";
let currentMinutes = 15;
let chart = null;

function colorForStatus(status) {
  if (status === "Good") return "#22c55e";
  if (status === "Moderate") return "#eab308";
  if (status === "Sensitive") return "#f97316";
  if (status === "Poor") return "#ef4444";
  return "#64748b";
}

function classForStatus(status) {
  if (status === "Good") return "good";
  if (status === "Moderate") return "moderate";
  if (status === "Sensitive") return "sensitive";
  if (status === "Poor") return "poor";
  return "nodata";
}

function gaugePercent(metric, value) {
  if (value === null || value === undefined) return 0;
  if (metric === "iaq") return Math.min(100, value / 200 * 100);
  if (metric === "voc") return Math.min(100, value / 2 * 100);
  if (metric === "pm25") return Math.min(100, value / 75 * 100);
  if (metric === "pm10") return Math.min(100, value / 250 * 100);
  if (metric === "co2") return Math.min(100, value / 2000 * 100);
  if (metric === "temperature") return Math.min(100, Math.max(0, (value - 10) / 30 * 100));
  if (metric === "humidity") return Math.min(100, value);
  if (metric === "pressure") return Math.min(100, Math.max(0, (value - 90000) / 20000 * 100));
  return 0;
}

function setGauge(metric, value, status) {
  const gauge = document.getElementById(metric + "Gauge");
  const pct = gaugePercent(metric, value);
  const deg = pct * 3.6;
  const color = colorForStatus(status);
  gauge.style.background = `conic-gradient(${color} ${deg}deg, #1e293b ${deg}deg)`;
}

function setText(id, value) {
  document.getElementById(id).textContent =
    value === null || value === undefined ? "--" : value;
}

async function updateLatest() {
  const r = await fetch("/api/latest");
  const d = await r.json();

  setText("time", d.status === "ok" ? ("Updated " + d.time) : (d.message || d.status));
  setText("iaq", d.iaq);
  setText("voc", d.voc);
  setText("pm25", d.pm25);
  setText("pm10", d.pm10);
  setText("co2", d.co2);
  setText("temperature", d.temperature);
  setText("humidity", d.humidity);
  setText("pressure", d.pressure);
  setText("accuracy", d.iaq_accuracy);

  setText("iaqStatus", d.iaq_status);
  setText("vocStatus", d.voc_status);
  setText("pm25Status", d.pm25_status);
  setText("pm10Status", d.pm10_status);

  const overall = document.getElementById("overall");
  overall.textContent = d.overall || d.status || "Starting";
  overall.className = "overall " + classForStatus(d.overall);

  setGauge("iaq", d.iaq, d.iaq_status);
  setGauge("voc", d.voc, d.voc_status);
  setGauge("pm25", d.pm25, d.pm25_status);
  setGauge("pm10", d.pm10, d.pm10_status);
  setGauge("co2", d.co2, "Moderate");
  setGauge("temperature", d.temperature, "Good");
  setGauge("humidity", d.humidity, "Good");
  setGauge("pressure", d.pressure, "Good");
}

async function loadChart() {
  const r = await fetch(`/api/history/${currentMetric}/${currentMinutes}`);
  const rows = await r.json();

  const labels = rows.map(x => x.t.slice(11, 19));
  const values = rows.map(x => x.v);

  if (chart) chart.destroy();

  chart = new Chart(document.getElementById("chart"), {
    type: "line",
    data: {
      labels: labels,
      datasets: [{
        label: currentLabel,
        data: values,
        borderWidth: 4,
        tension: 0.35,
        pointRadius: 0
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      plugins: {
        legend: { labels: { color: "#f8fafc", font: { size: 16 } } }
      },
      scales: {
        x: { ticks: { color: "#94a3b8", maxTicksLimit: 6 }, grid: { color: "#1e293b" } },
        y: { ticks: { color: "#94a3b8" }, grid: { color: "#1e293b" } }
      }
    }
  });
}

function openChart(metric, label) {
  currentMetric = metric;
  currentLabel = label;
  document.getElementById("chartTitle").textContent = label;
  document.getElementById("modal").style.display = "block";
  setRange(currentMinutes);
}

function closeChart() {
  document.getElementById("modal").style.display = "none";
}

function setRange(minutes) {
  currentMinutes = minutes;
  document.querySelectorAll("#rangeButtons button").forEach(btn => btn.classList.remove("active"));

  document.querySelectorAll("#rangeButtons button").forEach(btn => {
    if (
      (minutes === 5 && btn.textContent === "5m") ||
      (minutes === 15 && btn.textContent === "15m") ||
      (minutes === 30 && btn.textContent === "30m") ||
      (minutes === 60 && btn.textContent === "1h") ||
      (minutes === 360 && btn.textContent === "6h") ||
      (minutes === 720 && btn.textContent === "12h") ||
      (minutes === 1440 && btn.textContent === "24h")
    ) {
      btn.classList.add("active");
    }
  });

  loadChart();
}

setInterval(updateLatest, 2000);
setInterval(() => {
  if (document.getElementById("modal").style.display === "block") loadChart();
}, 10000);

updateLatest();
</script>
</body>
</html>
"""
from flask import render_template

@app.route("/")
def home():
    return render_template_string(HTML)


threading.Thread(target=sensor_loop, daemon=True).start()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
