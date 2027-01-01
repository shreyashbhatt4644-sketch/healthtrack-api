# HealthTrack API

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)
![Tests](https://img.shields.io/badge/tests-11%20passing-brightgreen)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

A health-metrics REST API on Python's stdlib `http.server`: BMI, BMR/TDEE
(Mifflin-St Jeor), calorie/water/step logging in SQLite and a weekly
summary endpoint. Built by [Shreyash Bhatt](https://github.com/shreyashbhatt4644-sketch).

> **Disclaimer: educational demo only — not medical advice.** This software
> does not diagnose or treat anything and does not replace guidance from a
> qualified health professional. Every API response carries this disclaimer.

## Problem

Fitness apps hide simple, well-known formulas behind accounts and ads.
HealthTrack exposes them as a clean, testable API you can self-host:
compute BMI/BMR/TDEE and log daily metrics with weekly rollups.

## How it works

```
POST /bmi    -> weight/height -> BMI + WHO category
POST /tdee   -> Mifflin-St Jeor BMR x activity factor -> TDEE
POST /logs   -> upsert one day's calories / water / steps / weight (SQLite)
GET  /logs?date=YYYY-MM-DD
GET  /summary/weekly?end=YYYY-MM-DD -> 7-day averages, totals, weight change
GET  /health, GET / (endpoint index + disclaimer)
```

## Run it

```bash
python3 app.py serve 8013        # API at http://localhost:8013 (seeds synthetic logs)
python3 app.py bmi 70 175
python3 app.py tdee 70 175 24 male moderate
python3 app.py summary
curl -X POST localhost:8013/bmi -H 'Content-Type: application/json' \
     -d '{"weight_kg": 70, "height_cm": 175}'
```

## Sample output (actual run)

```json
$ python3 app.py bmi 70 175
{"bmi": 22.9, "category": "normal", "disclaimer": "Educational demo only — not medical advice..."}

$ python3 app.py tdee 70 175 24 male moderate
{"bmr_kcal": 1679, "activity": "moderate", "activity_factor": 1.55, "tdee_kcal": 2602, ...}

$ python3 app.py summary        # over synthetic seeded logs
{"week_start": "2026-12-26", "week_end": "2027-01-01", "days_logged": 7,
  "avg_calories": 2255.7, "avg_water_ml": 1958.6, "avg_steps": 8624.3,
  "total_steps": 60370, "weight_change_kg": -0.2, "days_meeting_8000_steps": 3, ...}
```

BMR check: man, 70 kg, 175 cm, 24 y -> 10x70 + 6.25x175 - 5x24 + 5 = 1678.75 kcal.
Seeded daily logs are **synthetic**.

## Tests

```bash
python3 -m unittest discover -s tests -v   # 11 tests
```

Covers BMI categories, exact Mifflin-St Jeor values for both sexes,
activity factors, log upsert/validation, weekly summary, and full HTTP
end-to-end tests (real server on an ephemeral port: 200/201/400/404).

## Tech stack

Python 3 standard library · `http.server` REST API · SQLite

## Limitations

- Single-user, no authentication — a demo API, not a production health service.
- BMI/BMR formulas are population estimates; they say nothing about an
  individual's health. See the disclaimer above.

## Author

Shreyash Bhatt — BTech IT 2026 · Python, SQL, data engineering, LLM/RAG ·
[Portfolio](https://delightful-pasca-c817c2.netlify.app) ·
[LinkedIn](https://www.linkedin.com/in/shreyash-bhatt-60360b368) ·
[GitHub](https://github.com/shreyashbhatt4644-sketch)
