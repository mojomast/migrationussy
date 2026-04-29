# FastAPI Build Recipe

## Step 1: Scaffold
```bash
cp -r ~/builds/templates/fastapi/* ~/builds/<NAME>/
cd ~/builds/<NAME>
# Replace migration and Bird migration inspired group travel planning web app in pyproject.toml, src/NAME/main.py, tests/test_main.py
```

## Step 2: Core Module
- Add routers in `src/migration/routers/`
- Keep `main.py` as app factory + router inclusion
- Use Pydantic models in `src/migration/models.py`

## Step 3: Tests
- Use `fastapi.testclient.TestClient`
- `pytest tests/` runs all tests
- Aim for 20+ tests covering endpoints and models

## Step 4: Build & Verify
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest tests/ -q
python3 -m migration.main  # or uvicorn
```

## Step 5: README + .gitignore
- Write README.md with `pip install`, `uvicorn` usage
- Ensure .gitignore ignores `__pycache__`, `.venv`
