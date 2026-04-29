# Migration Flock Planner

Migration is a Python FastAPI web app for group travel planning through an ornithology metaphor. Travelers become birds in a flock: each has magnetic destination pull, wing loading (budget/constraints), energy, phenological availability windows, and optional partial migration dates. The app computes a collective flyway, stopover timing, V-formation leadership rotation, partial migration participation, readiness/fairness/alignment scores, and an exportable itinerary summary.

## Features

- HTML web form for normal users to enter:
  - travelers, ranked destinations, budgets, energy levels, interests and constraints
  - availability windows, optional join/leave dates for partial migration
  - candidate destinations with costs, seasonal timing, tags and rest quality
- JSON API endpoints for programmatic planning.
- Borda-count-inspired magnetic alignment scoring.
- Stopover ecology recommendations for rest days and seasonal/phenological matches.
- V-formation leadership rotation to reduce planner burnout.
- Partial migration handling for travelers joining late or leaving early.
- Readiness, fairness, alignment, budget and Zugunruhe countdown outputs.
- Plaintext/Markdown itinerary export.

## Project layout

```text
src/migration/
  app/main.py              # FastAPI app, form parsing, endpoints
  app/templates/index.html # Jinja UI
  app/static/style.css     # Web styling
  models.py                # Pydantic domain models
  planner.py               # Travel planning algorithms
tests/test_main.py         # Unit and web tests with pytest/TestClient
```

## Install

From the project directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Run the web app

```bash
uvicorn migration.app.main:app --reload
```

Open <http://127.0.0.1:8000/>. The home page is prefilled with a sample four-person Portugal flock so you can submit immediately or edit the data.

## Form input formats

Traveler rows are pipe-separated, one traveler per line:

```text
name|dest1,dest2|budget|energy(1-5)|interests|constraints|available_start|available_end|join_date|leave_date
```

Example:

```text
Ari|Lisbon,Porto,Madeira|1200|4|food,music||2026-05-08|2026-05-20||
Cy|Madeira,Lisbon,Porto|1100|5|nature,music||2026-05-10|2026-05-14||2026-05-14
```

Destination rows are pipe-separated, one destination per line:

```text
name|cost_per_day|recommended_days|tags|rest_quality(1-5)|season_start|season_end
```

Example:

```text
Lisbon|120|3|food,history,music|4|2026-03-01|2026-06-30
Porto|105|2|food,history,rest|5|2026-04-01|2026-06-30
```

## JSON API usage

Fetch the sample request:

```bash
curl http://127.0.0.1:8000/api/sample
```

Generate a plan:

```bash
curl -X POST http://127.0.0.1:8000/api/plan \
  -H 'Content-Type: application/json' \
  -d @sample.json
```

Minimal payload shape:

```json
{
  "trip_start": "2026-05-10",
  "trip_end": "2026-05-16",
  "travelers": [
    {
      "name": "Ari",
      "destinations": ["Lisbon", "Porto"],
      "budget": 1200,
      "energy": 4,
      "interests": ["food"],
      "constraints": [],
      "availability": {"start": "2026-05-08", "end": "2026-05-20"}
    }
  ],
  "destinations": [
    {
      "name": "Lisbon",
      "cost_per_day": 120,
      "recommended_days": 3,
      "tags": ["food", "history"],
      "rest_quality": 4,
      "seasonal_start": "2026-03-01",
      "seasonal_end": "2026-06-30"
    }
  ]
}
```

Other endpoints:

- `GET /` — HTML planner
- `POST /plan` — HTML form submission
- `GET /api/sample` — sample JSON input
- `POST /api/plan` — JSON plan output
- `POST /api/parse-form` — parse pipe-separated form text to JSON
- `GET /export` — sample Markdown itinerary export

## Run tests

```bash
pytest tests/ -q
```

The test suite covers domain validation, scoring, flyway generation, stopover allocation, partial migration handling, leadership fairness, form parsing, HTML pages and JSON endpoints.
