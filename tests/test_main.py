from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from migration.app.main import app, parse_destinations, parse_travelers
from migration.models import DateWindow, Destination, PlanRequest, Traveler
from migration.planner import (
    active_travelers_for,
    allocate_stopover_days,
    borda_destination_scores,
    budget_status,
    choose_flyway,
    common_window,
    fairness_score,
    generate_plan,
    make_leadership_rotation,
    sample_request,
)

client = TestClient(app)


def make_request() -> PlanRequest:
    return sample_request()


def test_date_window_rejects_inverted_dates():
    with pytest.raises(ValidationError):
        DateWindow(start=date(2026, 1, 2), end=date(2026, 1, 1))


def test_date_window_overlap():
    a = DateWindow(start=date(2026, 1, 1), end=date(2026, 1, 10))
    b = DateWindow(start=date(2026, 1, 8), end=date(2026, 1, 20))
    assert a.overlap(b) == DateWindow(start=date(2026, 1, 8), end=date(2026, 1, 10))


def test_traveler_splits_text_lists_and_detects_partial():
    traveler = Traveler(
        name=" Wren ",
        destinations="Paris, Rome",
        budget=500,
        energy=3,
        interests="food, art",
        constraints="quiet mornings",
        availability=DateWindow(start=date(2026, 4, 1), end=date(2026, 4, 5)),
        leave_date=date(2026, 4, 4),
    )
    assert traveler.name == "Wren"
    assert traveler.destinations == ["Paris", "Rome"]
    assert traveler.is_partial_migrant is True
    assert traveler.active_window.end == date(2026, 4, 4)


def test_traveler_rejects_leave_after_availability():
    with pytest.raises(ValidationError):
        Traveler(
            name="Late",
            destinations=["Paris"],
            budget=500,
            energy=3,
            availability=DateWindow(start=date(2026, 4, 1), end=date(2026, 4, 5)),
            leave_date=date(2026, 4, 6),
        )


def test_destination_splits_tags_and_season_window():
    destination = Destination(name=" Kyoto ", cost_per_day=100, recommended_days=2, tags="blossoms, food", rest_quality=4, seasonal_start=date(2026, 3, 1), seasonal_end=date(2026, 4, 30))
    assert destination.name == "Kyoto"
    assert destination.tags == ["blossoms", "food"]
    assert destination.seasonal_window.days == 61


def test_borda_scores_prioritize_collective_pull():
    req = make_request()
    scores = borda_destination_scores(req.travelers, req.destinations)
    assert scores["Lisbon"] > scores["Madrid"]
    assert scores["Porto"] > 0


def test_common_window_detects_no_full_overlap_for_sample():
    req = make_request()
    assert common_window(req.travelers, req.trip_window) is None


def test_active_travelers_respects_partial_migration():
    req = make_request()
    active = active_travelers_for(DateWindow(start=date(2026, 5, 15), end=date(2026, 5, 16)), req.travelers)
    names = {t.name for t in active}
    assert "Cy" not in names
    assert "Dee" in names


def test_choose_flyway_limits_to_trip_days_and_candidates():
    req = make_request()
    flyway = choose_flyway(req)
    assert 1 <= len(flyway) <= min(5, req.trip_window.days, len(req.destinations))
    assert flyway[0].name in {"Lisbon", "Porto"}


def test_allocate_stopover_days_sum_to_trip_days():
    req = make_request()
    flyway = choose_flyway(req)
    days = allocate_stopover_days(flyway, req.trip_window.days)
    assert sum(days) == req.trip_window.days
    assert all(day >= 1 for day in days)


def test_leadership_rotation_assigns_each_destination_once():
    req = make_request()
    flyway = choose_flyway(req)
    rotation = make_leadership_rotation(req.travelers, flyway)
    assigned = [dest for dests in rotation.values() for dest in dests]
    assert sorted(assigned) == sorted([d.name for d in flyway])


def test_fairness_score_penalizes_spread():
    travelers = make_request().travelers[:3]
    assert fairness_score({"Ari": ["A", "B"], "Bea": [], "Cy": []}, travelers) == 50.0


def test_budget_status_categories():
    travelers = [Traveler(name="A", destinations=["X"], budget=100, energy=3, availability=DateWindow(start=date(2026, 1, 1), end=date(2026, 1, 2)))]
    assert budget_status(50, travelers, 0.1) == "Comfortable under flock budget"
    assert budget_status(95, travelers, 0.1) == "Within budget but buffer is thin"
    assert budget_status(120, travelers, 0.1) == "Over declared flock budget"


def test_generate_plan_contains_required_migration_features():
    plan = generate_plan(make_request(), today=date(2026, 4, 29))
    assert plan.flyway
    assert plan.stopovers
    assert plan.leadership_rotation
    assert plan.partial_migrations
    assert plan.readiness_score > 0
    assert plan.fairness_score >= 0
    assert plan.zugunruhe_countdown_days == 11
    assert "Migration Flock Itinerary" in plan.itinerary_markdown


def test_generate_plan_adds_seasonal_notes_and_rest_days():
    plan = generate_plan(make_request(), today=date(2026, 4, 29))
    assert any(stop.rest_day for stop in plan.stopovers)
    assert any("Phenology" in note for stop in plan.stopovers for note in stop.notes)


def test_parse_travelers_from_form_text():
    travelers = parse_travelers("A|Paris,Rome|1000|4|food,art|low stairs|2026-01-01|2026-01-10||2026-01-08")
    assert travelers[0].name == "A"
    assert travelers[0].destinations == ["Paris", "Rome"]
    assert travelers[0].leave_date == date(2026, 1, 8)


def test_parse_destinations_from_form_text():
    destinations = parse_destinations("Paris|180|3|food,art|4|2026-01-01|2026-12-31")
    assert destinations[0].name == "Paris"
    assert destinations[0].seasonal_end == date(2026, 12, 31)


def test_home_page_renders_form_and_sample_plan():
    response = client.get("/")
    assert response.status_code == 200
    assert "Migration Flock Planner" in response.text
    assert "V-formation leader" in response.text
    assert "Flyway" in response.text


def test_api_sample_returns_valid_request():
    response = client.get("/api/sample")
    assert response.status_code == 200
    data = response.json()
    assert len(data["travelers"]) >= 4
    assert data["destinations"][0]["name"] == "Lisbon"


def test_api_plan_returns_scores_and_stopovers():
    payload = client.get("/api/sample").json()
    response = client.post("/api/plan", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["readiness_score"] > 0
    assert data["fairness_score"] >= 0
    assert data["stopovers"][0]["leader"]
    assert "itinerary_markdown" in data


def test_api_plan_rejects_bad_payload():
    response = client.post("/api/plan", json={"travelers": [], "destinations": []})
    assert response.status_code == 422


def test_form_post_renders_generated_plan():
    sample = client.get("/api/sample").json()
    travelers_text = "\n".join(
        f"{t['name']}|{','.join(t['destinations'])}|{t['budget']}|{t['energy']}|{','.join(t['interests'])}|{','.join(t['constraints'])}|{t['availability']['start']}|{t['availability']['end']}|{t.get('join_date') or ''}|{t.get('leave_date') or ''}"
        for t in sample["travelers"]
    )
    destinations_text = "\n".join(
        f"{d['name']}|{d['cost_per_day']}|{d['recommended_days']}|{','.join(d['tags'])}|{d['rest_quality']}|{d.get('seasonal_start') or ''}|{d.get('seasonal_end') or ''}"
        for d in sample["destinations"]
    )
    response = client.post(
        "/plan",
        data={"trip_start": sample["trip_start"], "trip_end": sample["trip_end"], "travelers_text": travelers_text, "destinations_text": destinations_text},
    )
    assert response.status_code == 200
    assert "Exportable itinerary summary" in response.text
    assert "Partial migrations" in response.text


def test_form_post_validation_error():
    response = client.post(
        "/plan",
        data={"trip_start": "2026-01-01", "trip_end": "2026-01-02", "travelers_text": "bad", "destinations_text": "bad"},
    )
    assert response.status_code == 422
    assert "Could not plan" in response.text


def test_parse_form_endpoint():
    response = client.post(
        "/api/parse-form",
        json={
            "trip_start": "2026-01-01",
            "trip_end": "2026-01-04",
            "travelers_text": "A|Paris|900|3|food||2026-01-01|2026-01-04||",
            "destinations_text": "Paris|100|2|food|4||",
        },
    )
    assert response.status_code == 200
    assert response.json()["travelers"][0]["name"] == "A"


def test_export_plaintext_contains_markdown():
    response = client.get("/export")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert "# Migration Flock Itinerary" in response.text
