"""FastAPI web application for Migration."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from migration.models import DateWindow, Destination, PlanRequest, Traveler
from migration.planner import generate_plan, sample_request

BASE_DIR = Path(__file__).resolve().parent
app = FastAPI(
    title="Migration Flock Planner",
    description="Bird-migration-inspired group travel planning with flyways, stopovers, V-formation leadership, partial migrations and readiness scores.",
    version="0.1.0",
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def _split_lines(text: str) -> list[str]:
    return [line.strip() for line in text.replace(";", "\n").splitlines() if line.strip()]


def parse_travelers(text: str) -> list[Traveler]:
    """Parse form lines: name|dest1,dest2|budget|energy|interests|constraints|start|end|join|leave."""
    travelers: list[Traveler] = []
    for idx, line in enumerate(_split_lines(text), start=1):
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 8:
            raise ValueError(f"Traveler line {idx} needs at least 8 pipe-separated fields")
        join = date.fromisoformat(parts[8]) if len(parts) > 8 and parts[8] else None
        leave = date.fromisoformat(parts[9]) if len(parts) > 9 and parts[9] else None
        travelers.append(
            Traveler(
                name=parts[0],
                destinations=parts[1],
                budget=float(parts[2]),
                energy=int(parts[3]),
                interests=parts[4],
                constraints=parts[5],
                availability=DateWindow(start=date.fromisoformat(parts[6]), end=date.fromisoformat(parts[7])),
                join_date=join,
                leave_date=leave,
            )
        )
    return travelers


def parse_destinations(text: str) -> list[Destination]:
    """Parse form lines: name|cost_per_day|recommended_days|tags|rest_quality|season_start|season_end."""
    destinations: list[Destination] = []
    for idx, line in enumerate(_split_lines(text), start=1):
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 5:
            raise ValueError(f"Destination line {idx} needs at least 5 pipe-separated fields")
        seasonal_start = date.fromisoformat(parts[5]) if len(parts) > 5 and parts[5] else None
        seasonal_end = date.fromisoformat(parts[6]) if len(parts) > 6 and parts[6] else None
        destinations.append(
            Destination(
                name=parts[0],
                cost_per_day=float(parts[1]),
                recommended_days=int(parts[2]),
                tags=parts[3],
                rest_quality=int(parts[4]),
                seasonal_start=seasonal_start,
                seasonal_end=seasonal_end,
            )
        )
    return destinations


def sample_form_values() -> dict[str, str]:
    req = sample_request()
    travelers = []
    for t in req.travelers:
        travelers.append(
            "|".join(
                [
                    t.name,
                    ",".join(t.destinations),
                    str(int(t.budget)),
                    str(t.energy),
                    ",".join(t.interests),
                    ",".join(t.constraints),
                    t.availability.start.isoformat(),
                    t.availability.end.isoformat(),
                    t.join_date.isoformat() if t.join_date else "",
                    t.leave_date.isoformat() if t.leave_date else "",
                ]
            )
        )
    destinations = []
    for d in req.destinations:
        destinations.append(
            "|".join(
                [
                    d.name,
                    str(int(d.cost_per_day)),
                    str(d.recommended_days),
                    ",".join(d.tags),
                    str(d.rest_quality),
                    d.seasonal_start.isoformat() if d.seasonal_start else "",
                    d.seasonal_end.isoformat() if d.seasonal_end else "",
                ]
            )
        )
    return {
        "trip_start": req.trip_start.isoformat(),
        "trip_end": req.trip_end.isoformat(),
        "travelers_text": "\n".join(travelers),
        "destinations_text": "\n".join(destinations),
    }


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    sample_plan = generate_plan(sample_request(), today=date(2026, 4, 29))
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"form": sample_form_values(), "plan": sample_plan, "error": None},
    )


@app.post("/plan", response_class=HTMLResponse)
def create_plan_page(
    request: Request,
    trip_start: Annotated[str, Form()],
    trip_end: Annotated[str, Form()],
    travelers_text: Annotated[str, Form()],
    destinations_text: Annotated[str, Form()],
) -> HTMLResponse:
    form = {
        "trip_start": trip_start,
        "trip_end": trip_end,
        "travelers_text": travelers_text,
        "destinations_text": destinations_text,
    }
    try:
        plan_request = PlanRequest(
            trip_start=date.fromisoformat(trip_start),
            trip_end=date.fromisoformat(trip_end),
            travelers=parse_travelers(travelers_text),
            destinations=parse_destinations(destinations_text),
        )
        plan = generate_plan(plan_request)
        return templates.TemplateResponse(request=request, name="index.html", context={"form": form, "plan": plan, "error": None})
    except (ValueError, ValidationError) as exc:
        return templates.TemplateResponse(request=request, name="index.html", context={"form": form, "plan": None, "error": str(exc)}, status_code=422)


@app.post("/api/plan")
def create_plan_json(plan_request: PlanRequest) -> dict:
    plan = generate_plan(plan_request)
    return plan.model_dump(mode="json")


@app.get("/api/sample")
def sample_json() -> dict:
    return sample_request().model_dump(mode="json")


@app.get("/export", response_class=PlainTextResponse)
def export_sample() -> str:
    return generate_plan(sample_request(), today=date(2026, 4, 29)).itinerary_markdown


@app.post("/api/parse-form")
def parse_form_json(payload: dict) -> dict:
    try:
        plan_request = PlanRequest(
            trip_start=date.fromisoformat(payload["trip_start"]),
            trip_end=date.fromisoformat(payload["trip_end"]),
            travelers=parse_travelers(payload["travelers_text"]),
            destinations=parse_destinations(payload["destinations_text"]),
        )
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=f"Missing field: {exc.args[0]}") from exc
    except (ValueError, ValidationError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return plan_request.model_dump(mode="json")


def cli() -> None:
    """Run a quick sample generation in CLI contexts."""
    print(json.dumps(generate_plan(sample_request()).model_dump(mode="json"), indent=2))


if __name__ == "__main__":
    cli()
