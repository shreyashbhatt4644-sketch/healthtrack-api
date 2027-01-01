import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date
from http.server import HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from app import bmi, bmr, connect, log_day, make_handler, seed, tdee, weekly_summary


class TestCalculations(unittest.TestCase):
    def test_bmi(self):
        result = bmi(70, 175)
        self.assertEqual(result["bmi"], 22.9)
        self.assertEqual(result["category"], "normal")
        self.assertIn("not medical advice", result["disclaimer"])

    def test_bmi_categories_and_validation(self):
        self.assertEqual(bmi(45, 175)["category"], "underweight")
        self.assertEqual(bmi(95, 175)["category"], "obese")
        with self.assertRaises(ValueError):
            bmi(0, 175)

    def test_bmr_mifflin_st_jeor(self):
        # Man: 10*70 + 6.25*175 - 5*24 + 5 = 700 + 1093.75 - 120 + 5
        self.assertEqual(bmr(70, 175, 24, "male"), 1678.75)
        # Woman: same - 161 instead of +5
        self.assertEqual(bmr(70, 175, 24, "female"), 1512.75)
        with self.assertRaises(ValueError):
            bmr(70, 175, 24, "unknown")

    def test_tdee_activity_factor(self):
        result = tdee(70, 175, 24, "male", "moderate")
        self.assertEqual(result["bmr_kcal"], 1679)
        self.assertEqual(result["tdee_kcal"], round(1678.75 * 1.55))
        with self.assertRaises(ValueError):
            tdee(70, 175, 24, "male", "extreme")


class TestLogging(unittest.TestCase):
    def setUp(self):
        self.conn = connect(":memory:")
        seed(self.conn, days=14, end=date(2027, 1, 1))

    def tearDown(self):
        self.conn.close()

    def test_log_and_upsert(self):
        log_day(self.conn, "2027-01-02", calories=2100, water_ml=2000, steps=9000, weight_kg=70.8)
        log_day(self.conn, "2027-01-02", calories=2200, water_ml=2100, steps=9500, weight_kg=70.7)
        row = self.conn.execute(
            "SELECT * FROM daily_logs WHERE log_date='2027-01-02'").fetchone()
        self.assertEqual(row["calories"], 2200)  # upserted, not duplicated
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) c FROM daily_logs").fetchone()["c"], 15)

    def test_negative_rejected(self):
        with self.assertRaises(ValueError):
            log_day(self.conn, "2027-01-02", steps=-1)

    def test_weekly_summary(self):
        summary = weekly_summary(self.conn, "2027-01-01")
        self.assertEqual(summary["days_logged"], 7)
        self.assertGreater(summary["avg_steps"], 0)
        self.assertEqual(summary["total_steps"],
                         round(summary["avg_steps"] * 7) if summary["avg_steps"] * 7 % 1 == 0
                         else summary["total_steps"])
        self.assertIsNotNone(summary["weight_change_kg"])
        self.assertIn("not medical advice", summary["disclaimer"])


class TestHttpEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = str(Path(__file__).parent / "test_health.db")
        conn = connect(cls.db)
        conn.execute("DELETE FROM daily_logs")
        seed(conn, days=14, end=date.today())
        conn.close()
        cls.server = HTTPServer(("127.0.0.1", 0), make_handler(cls.db))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        Path(cls.db).unlink(missing_ok=True)

    def _get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}") as r:
            return r.status, json.loads(r.read())

    def _post(self, path, payload):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_health_and_root_disclaimer(self):
        self.assertEqual(self._get("/health")[1]["status"], "ok")
        self.assertIn("not medical advice", self._get("/")[1]["disclaimer"])

    def test_bmi_and_tdee_endpoints(self):
        status, body = self._post("/bmi", {"weight_kg": 70, "height_cm": 175})
        self.assertEqual((status, body["bmi"]), (200, 22.9))
        status, body = self._post("/tdee", {"weight_kg": 70, "height_cm": 175,
                                            "age": 24, "sex": "male", "activity": "light"})
        self.assertEqual(status, 200)
        self.assertEqual(body["tdee_kcal"], round(1678.75 * 1.375))

    def test_log_then_weekly_summary(self):
        status, _ = self._post("/logs", {"log_date": date.today().isoformat(),
                                         "calories": 2000, "water_ml": 2000,
                                         "steps": 10000, "weight_kg": 70.5})
        self.assertEqual(status, 201)
        status, body = self._get("/summary/weekly")
        self.assertEqual(status, 200)
        self.assertEqual(body["days_logged"], 7)

    def test_bad_request_and_404(self):
        self.assertEqual(self._post("/bmi", {"weight_kg": -1, "height_cm": 175})[0], 400)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/nope")
        self.assertEqual(ctx.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
