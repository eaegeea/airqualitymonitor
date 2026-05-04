import sqlite3
from pathlib import Path

# Database path (same directory as this script)
DB_PATH = Path(__file__).resolve().parent / "db.sqlite"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # Create table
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

    # Helpful index for time-series queries
    c.execute("""
        CREATE INDEX IF NOT EXISTS idx_timestamp
        ON readings(timestamp)
    """)

    conn.commit()
    conn.close()

    print(f"Database initialized at {DB_PATH}")

if __name__ == "__main__":
    init_db()