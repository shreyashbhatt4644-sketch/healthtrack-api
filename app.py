"""HealthTrack API — health-metrics REST API (Python stdlib http.server).

BMI, BMR/TDEE via the Mifflin-St Jeor equation, and calorie / water / step
logging in SQLite with a weekly summary endpoint.

DISCLAIMER: educational/demo software only. It is NOT medical advice and
does not diagnose, treat or replace guidance from a qualified professional.
Sample data is synthetic and labelled as such.
"""
import json
import sqlite3
import sys
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE = Path(__file__).parent
DEFAULT_DB = BASE / "health.db"
DISCLAIMER = ("Educational demo only — not medical advice. "
              "Consult a qualified health professional for personal guidance.")
ACTIVITY_FACTORS = {"sedentary": 1.2, "light": 1.375, "moderate": 1.55,
                    "active": 1.725, "athlete": 1.9}


def bmi(weight_kg, height_cm):
    if weight_kg <= 0 or height_cm <= 0:
        raise ValueError("weight_kg and height_cm must be positive")
    value = weight_kg / (height_cm / 100) ** 2
    category = ("underweight" if value < 18.5 else "normal" if value < 25
                else "overweight" if value < 30 else "obese")
    return {"bmi": round(value, 1), "category": category, "disclaimer": DISCLAIMER}


def bmr(weight_kg, height_cm, age, sex):
    """Mifflin-St Jeor: men 10w+6.25h-5a+5, women 10w+6.25h-5a-161."""
    if weight_kg <= 0 or height_cm <= 0 or not (0 < age < 130):
        raise ValueError("weight_kg, height_cm and a plausible age are required")
    if sex not in ("male", "female"):
        raise ValueError("sex must be 'male' or 'female'")
    base = 10 * weight_kg + 6.25 * height_cm - 5 * age
    return base + 5 if sex == "male" else base - 161


def tdee(weight_kg, height_cm, age, sex, activity="moderate"):
    if activity not in ACTIVITY_FACTORS:
        raise ValueError(f"activity must be one of {sorted(ACTIVITY_FACTORS)}")
    b = bmr(weight_kg, height_cm, age, sex)
    return {"bmr_kcal": round(b), "activity": activity,
            "activity_factor": ACTIVITY_FACTORS[activity],
            "tdee_kcal": round(b * ACTIVITY_FACTORS[activity]),
            "disclaimer": DISCLAIMER}


def connect(db_path=DEFAULT_DB):
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE IF NOT EXISTS daily_logs (
        log_date TEXT PRIMARY KEY, calories INTEGER NOT NULL DEFAULT 0,
        water_ml INTEGER NOT NULL DEFAULT 0, steps INTEGER NOT NULL DEFAULT 0,
        weight_kg REAL)""")
    return conn


def seed(conn, days=14, end=None):
    """Deterministic synthetic sample logs (labelled synthetic)."""
    end = end or date.today()
    rows = []
    for d in range(days):
        day = end - timedelta(days=days - 1 - d)
        rows.append((day.isoformat(), 1950 + (d * 37) % 450, 1600 + (d * 113) % 900,
                     5200 + (d * 731) % 6800, round(71.5 - d * 0.04, 1)))
    conn.executemany("INSERT OR REPLACE INTO daily_logs VALUES (?,?,?,?,?)", rows)
    conn.commit()
    return len(rows)


def log_day(conn, log_date, calories=0, water_ml=0, steps=0, weight_kg=None):
    date.fromisoformat(log_date)  # validate
    if min(calories, water_ml, steps) < 0:
        raise ValueError("calories, water_ml and steps cannot be negative")
    conn.execute(
        "INSERT INTO daily_logs VALUES (?,?,?,?,?) "
        "ON CONFLICT(log_date) DO UPDATE SET calories=excluded.calories, "
        "water_ml=excluded.water_ml, steps=excluded.steps, weight_kg=excluded.weight_kg",
        (log_date, int(calories), int(water_ml), int(steps), weight_kg))
    conn.commit()
    return get_day(conn, log_date)


def get_day(conn, log_date):
    row = conn.execute("SELECT * FROM daily_logs WHERE log_date=?", (log_date,)).fetchone()
    return dict(row) if row else None


def weekly_summary(conn, end_date=None):
    end = date.fromisoformat(end_date) if end_date else date.today()
    start = end - timedelta(days=6)
    rows = conn.execute(
        "SELECT * FROM daily_logs WHERE log_date BETWEEN ? AND ? ORDER BY log_date",
        (start.isoformat(), end.isoformat())).fetchall()
    n = len(rows)
    def avg(key):
        return round(sum(r[key] for r in rows) / n, 1) if n else 0
    weights = [r["weight_kg"] for r in rows if r["weight_kg"] is not None]
    return {
        "week_start": start.isoformat(), "week_end": end.isoformat(), "days_logged": n,
        "avg_calories": avg("calories"), "avg_water_ml": avg("water_ml"),
        "avg_steps": avg("steps"), "total_steps": sum(r["steps"] for r in rows),
        "weight_change_kg": round(weights[-1] - weights[0], 2) if len(weights) >= 2 else None,
        "days_meeting_8000_steps": sum(1 for r in rows if r["steps"] >= 8000),
        "disclaimer": DISCLAIMER,
    }


def make_handler(db_path):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, payload):
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed, q = urlparse(self.path), parse_qs(urlparse(self.path).query)
            conn = connect(db_path)
            try:
                if parsed.path == "/":
                    self._send(200, {"service": "HealthTrack API", "disclaimer": DISCLAIMER,
                                     "endpoints": ["GET /health", "POST /bmi", "POST /tdee",
                                                   "POST /logs", "GET /logs?date=YYYY-MM-DD",
                                                   "GET /summary/weekly?end=YYYY-MM-DD"]})
                elif parsed.path == "/health":
                    self._send(200, {"status": "ok"})
                elif parsed.path == "/logs":
                    day = get_day(conn, q.get("date", [date.today().isoformat()])[0])
                    self._send(200 if day else 404, day or {"error": "no log for that date"})
                elif parsed.path == "/summary/weekly":
                    self._send(200, weekly_summary(conn, q.get("end", [None])[0]))
                else:
                    self._send(404, {"error": "not found"})
            except ValueError as exc:
                self._send(400, {"error": str(exc)})
            finally:
                conn.close()

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            try:
                data = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                return self._send(400, {"error": "invalid JSON body"})
            conn = connect(db_path)
            try:
                if self.path == "/bmi":
                    self._send(200, bmi(float(data["weight_kg"]), float(data["height_cm"])))
                elif self.path == "/tdee":
                    self._send(200, tdee(float(data["weight_kg"]), float(data["height_cm"]),
                                         int(data["age"]), data["sex"],
                                         data.get("activity", "moderate")))
                elif self.path == "/logs":
                    self._send(201, log_day(conn, data["log_date"], data.get("calories", 0),
                                            data.get("water_ml", 0), data.get("steps", 0),
                                            data.get("weight_kg")))
                else:
                    self._send(404, {"error": "not found"})
            except (KeyError, TypeError, ValueError) as exc:
                self._send(400, {"error": f"bad request: {exc}"})
            finally:
                conn.close()

        def log_message(self, *args):
            pass

    return Handler


def serve(db_path=DEFAULT_DB, port=8013):
    conn = connect(db_path)
    if conn.execute("SELECT COUNT(*) c FROM daily_logs").fetchone()["c"] == 0:
        seed(conn)
    conn.close()
    print(f"HealthTrack API at http://localhost:{port}  — {DISCLAIMER}")
    HTTPServer(("127.0.0.1", port), make_handler(db_path)).serve_forever()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "serve"
    if cmd == "serve":
        serve(port=int(argv[1]) if len(argv) > 1 else 8013)
    elif cmd == "bmi" and len(argv) == 3:
        print(json.dumps(bmi(float(argv[1]), float(argv[2])), indent=2))
    elif cmd == "tdee" and len(argv) >= 5:
        print(json.dumps(tdee(float(argv[1]), float(argv[2]), int(argv[3]), argv[4],
                              argv[5] if len(argv) > 5 else "moderate"), indent=2))
    elif cmd == "summary":
        conn = connect()
        if conn.execute("SELECT COUNT(*) c FROM daily_logs").fetchone()["c"] == 0:
            seed(conn)
        print(json.dumps(weekly_summary(conn), indent=2))
        conn.close()
    else:
        print("Usage: python3 app.py [serve [port] | bmi WEIGHT_KG HEIGHT_CM | "
              "tdee WEIGHT_KG HEIGHT_CM AGE male|female [activity] | summary]")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
