"""Domain logic for bird-migration-inspired group travel plans."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from statistics import mean

from .models import DateWindow, Destination, PlanRequest, PlanSummary, Stopover, Traveler


def borda_destination_scores(travelers: list[Traveler], destinations: list[Destination]) -> dict[str, float]:
    """Score destinations using ranked magnetic pull and interest/tag overlap."""
    candidate_names = [d.name for d in destinations]
    normalized = {name.lower(): name for name in candidate_names}
    scores = {name: 0.0 for name in candidate_names}
    for traveler in travelers:
        weight = 1 + (traveler.energy - 3) * 0.08
        ranked = [normalized.get(item.lower(), item) for item in traveler.destinations]
        for index, desired in enumerate(ranked):
            if desired in scores:
                scores[desired] += (len(candidate_names) - index) * weight
        interest_set = {i.lower() for i in traveler.interests}
        for destination in destinations:
            overlap = interest_set.intersection(destination.tags)
            if overlap:
                scores[destination.name] += 0.75 * len(overlap)
    return scores


def common_window(travelers: list[Traveler], requested: DateWindow) -> DateWindow | None:
    """Return requested window only when every traveler is available for the whole trip.

    The planner still supports partial migration, but readiness should distinguish a
    full-flock date window from a smaller overlap where some birds join late or leave
    early.
    """
    for traveler in travelers:
        if traveler.availability.start > requested.start or traveler.availability.end < requested.end:
            return None
    return requested


def active_travelers_for(stop_window: DateWindow, travelers: list[Traveler]) -> list[Traveler]:
    """Travelers active for at least part of a stopover."""
    active: list[Traveler] = []
    for traveler in travelers:
        if traveler.active_window.overlap(stop_window):
            active.append(traveler)
    return active


def choose_flyway(request: PlanRequest) -> list[Destination]:
    """Choose a practical flyway ordered by collective magnetic alignment."""
    scores = borda_destination_scores(request.travelers, request.destinations)
    trip_days = request.trip_window.days
    # Leave at least one day per selected destination and prefer 2-5 stops for readability.
    max_stops = max(1, min(len(request.destinations), trip_days, 5))
    ordered = sorted(
        request.destinations,
        key=lambda d: (scores[d.name], d.rest_quality, -d.cost_per_day, d.name.lower()),
        reverse=True,
    )
    return ordered[:max_stops]


def allocate_stopover_days(flyway: list[Destination], trip_days: int) -> list[int]:
    """Allocate trip days across the flyway without exceeding the total."""
    if not flyway:
        return []
    ideal = [d.recommended_days for d in flyway]
    days = [1 for _ in flyway]
    remaining = trip_days - len(flyway)
    index = 0
    while remaining > 0 and any(days[i] < ideal[i] for i in range(len(days))):
        if days[index] < ideal[index]:
            days[index] += 1
            remaining -= 1
        index = (index + 1) % len(days)
    index = 0
    while remaining > 0:
        days[index] += 1
        remaining -= 1
        index = (index + 1) % len(days)
    return days


def make_leadership_rotation(travelers: list[Traveler], flyway: list[Destination]) -> dict[str, list[str]]:
    """Rotate V-formation leadership with low-energy travelers leading less often."""
    if not travelers:
        return {}
    sorted_travelers = sorted(travelers, key=lambda t: (-t.energy, t.name.lower()))
    leaders: dict[str, list[str]] = defaultdict(list)
    counts = {t.name: 0 for t in sorted_travelers}
    for leg_index, destination in enumerate(flyway):
        # Pick the available traveler with the fewest leads; energy breaks ties.
        leader = min(sorted_travelers, key=lambda t: (counts[t.name], -t.energy, (leg_index + sorted_travelers.index(t)) % len(sorted_travelers)))
        counts[leader.name] += 1
        leaders[leader.name].append(destination.name)
    return dict(leaders)


def fairness_score(rotation: dict[str, list[str]], travelers: list[Traveler]) -> float:
    """Score leadership balance from 0-100."""
    if not travelers:
        return 0.0
    counts = [len(rotation.get(t.name, [])) for t in travelers]
    if max(counts) == 0:
        return 100.0
    spread = max(counts) - min(counts)
    return round(max(0.0, 100.0 - spread * 25.0), 2)


def alignment_for_destination(destination: Destination, travelers: list[Traveler], scores: dict[str, float]) -> float:
    if not travelers:
        return 0.0
    max_possible = max(1.0, len(travelers) * len(scores))
    interest_bonus = sum(1 for t in travelers if set(i.lower() for i in t.interests).intersection(destination.tags))
    return round(min(100.0, (scores.get(destination.name, 0.0) + interest_bonus) / max_possible * 100.0), 2)


def phenology_note(destination: Destination, window: DateWindow) -> str | None:
    seasonal = destination.seasonal_window
    if not seasonal:
        return None
    if seasonal.overlap(window):
        return "Phenology match: seasonal window overlaps this stopover."
    return "Phenology caution: outside the destination's best seasonal window."


def budget_status(estimated_total: float, travelers: list[Traveler], buffer: float) -> str:
    total_budget = sum(t.budget for t in travelers)
    if total_budget <= 0:
        return "No budget declared"
    if estimated_total <= total_budget * (1 - buffer):
        return "Comfortable under flock budget"
    if estimated_total <= total_budget:
        return "Within budget but buffer is thin"
    return "Over declared flock budget"


def readiness_score(request: PlanRequest, warnings: list[str], estimated_total: float) -> float:
    factors: list[float] = []
    all_have_destinations = all(t.destinations for t in request.travelers)
    factors.append(100.0 if all_have_destinations else 70.0)
    overlap = common_window(request.travelers, request.trip_window)
    factors.append(100.0 if overlap else 45.0)
    total_budget = sum(t.budget for t in request.travelers)
    if total_budget:
        factors.append(max(0.0, min(100.0, (total_budget / max(estimated_total, 1.0)) * 80.0)))
    factors.append(max(40.0, 100.0 - len(warnings) * 12.0))
    return round(mean(factors), 2)


def describe_partial_migrations(travelers: list[Traveler]) -> dict[str, str]:
    result: dict[str, str] = {}
    for traveler in travelers:
        if traveler.is_partial_migrant:
            result[traveler.name] = f"Active {traveler.active_window.start.isoformat()} to {traveler.active_window.end.isoformat()}"
    return result


def build_itinerary_markdown(summary: dict, stopovers: list[Stopover]) -> str:
    lines = ["# Migration Flock Itinerary", "", f"Flyway: {' → '.join(summary['flyway'])}", ""]
    lines.append(f"Readiness: {summary['readiness_score']}/100 | Fairness: {summary['fairness_score']}/100 | Alignment: {summary['alignment_score']}/100")
    lines.append("")
    for stop in stopovers:
        rest = " with a rest-day stopover" if stop.rest_day else ""
        lines.append(f"- **{stop.destination}** ({stop.start.isoformat()}–{stop.end.isoformat()}, {stop.nights} nights){rest}")
        lines.append(f"  - V-formation leader: {stop.leader}")
        lines.append(f"  - Active birds: {', '.join(stop.active_travelers) or 'none'}")
        for note in stop.notes:
            lines.append(f"  - {note}")
    if summary["partial_migrations"]:
        lines.extend(["", "## Partial migrations"])
        for name, description in summary["partial_migrations"].items():
            lines.append(f"- {name}: {description}")
    return "\n".join(lines)


def generate_plan(request: PlanRequest, today: date | None = None) -> PlanSummary:
    """Generate a complete flyway, stopover, rotation, readiness and export summary."""
    today = today or date.today()
    warnings: list[str] = []
    if common_window(request.travelers, request.trip_window) is None:
        warnings.append("Not every traveler is available for the full requested trip window; partial migration rules will be used.")

    flyway = choose_flyway(request)
    scores = borda_destination_scores(request.travelers, request.destinations)
    days_per_stop = allocate_stopover_days(flyway, request.trip_window.days)
    rotation = make_leadership_rotation(request.travelers, flyway)
    leader_by_destination = {dest: leader for leader, dests in rotation.items() for dest in dests}

    stopovers: list[Stopover] = []
    current = request.trip_start
    estimated_total = 0.0
    alignment_values: list[float] = []
    for destination, days in zip(flyway, days_per_stop):
        end = current + timedelta(days=days - 1)
        window = DateWindow(start=current, end=end)
        active = active_travelers_for(window, request.travelers)
        if not active:
            warnings.append(f"No active travelers overlap with {destination.name}; check partial migration dates.")
        notes: list[str] = []
        note = phenology_note(destination, window)
        if note:
            notes.append(note)
            if note.startswith("Phenology caution"):
                warnings.append(f"{destination.name} falls outside its seasonal timing.")
        if destination.rest_quality >= 4 or days >= 3:
            notes.append("Recommended stopover ecology: use one slow/rest day here.")
        if any(t.constraints for t in active):
            notes.append("Constraint-aware leg: review mobility/diet/pace needs before booking.")
        estimated_total += destination.cost_per_day * days * max(1, len(active))
        alignment = alignment_for_destination(destination, active or request.travelers, scores)
        alignment_values.append(alignment)
        stopovers.append(
            Stopover(
                destination=destination.name,
                start=current,
                end=end,
                nights=days,
                leader=leader_by_destination.get(destination.name, request.travelers[0].name),
                alignment_score=alignment,
                rest_day=destination.rest_quality >= 4 or days >= 3,
                notes=notes,
                active_travelers=[t.name for t in active],
            )
        )
        current = end + timedelta(days=1)

    partials = describe_partial_migrations(request.travelers)
    fair = fairness_score(rotation, request.travelers)
    align = round(mean(alignment_values), 2) if alignment_values else 0.0
    status = budget_status(estimated_total, request.travelers, request.budget_buffer)
    if status.startswith("Over"):
        warnings.append("Estimated route cost exceeds declared flock budget.")

    prelim = {
        "flyway": [d.name for d in flyway],
        "readiness_score": 0.0,
        "fairness_score": fair,
        "alignment_score": align,
        "partial_migrations": partials,
    }
    ready = readiness_score(request, warnings, estimated_total)
    prelim["readiness_score"] = ready
    markdown = build_itinerary_markdown(prelim, stopovers)
    return PlanSummary(
        flyway=prelim["flyway"],
        stopovers=stopovers,
        leadership_rotation=rotation,
        partial_migrations=partials,
        readiness_score=ready,
        fairness_score=fair,
        alignment_score=align,
        estimated_total_cost=round(estimated_total, 2),
        budget_status=status,
        zugunruhe_countdown_days=max(0, (request.trip_start - today).days),
        itinerary_markdown=markdown,
        warnings=warnings,
    )


def sample_request() -> PlanRequest:
    """Demo flock for the home page and tests."""
    return PlanRequest(
        trip_start=date(2026, 5, 10),
        trip_end=date(2026, 5, 16),
        travelers=[
            Traveler(name="Ari", destinations=["Lisbon", "Porto", "Madeira"], budget=1200, energy=4, interests=["food", "music"], constraints=[], availability=DateWindow(start=date(2026, 5, 8), end=date(2026, 5, 20))),
            Traveler(name="Bea", destinations=["Porto", "Lisbon", "Madrid"], budget=950, energy=3, interests=["history", "food"], constraints=["low stairs"], availability=DateWindow(start=date(2026, 5, 10), end=date(2026, 5, 17))),
            Traveler(name="Cy", destinations=["Madeira", "Lisbon", "Porto"], budget=1100, energy=5, interests=["nature", "music"], constraints=[], availability=DateWindow(start=date(2026, 5, 10), end=date(2026, 5, 14)), leave_date=date(2026, 5, 14)),
            Traveler(name="Dee", destinations=["Lisbon", "Madrid", "Porto"], budget=1000, energy=2, interests=["history", "rest"], constraints=["quiet mornings"], availability=DateWindow(start=date(2026, 5, 11), end=date(2026, 5, 16)), join_date=date(2026, 5, 11)),
        ],
        destinations=[
            Destination(name="Lisbon", cost_per_day=120, recommended_days=3, seasonal_start=date(2026, 3, 1), seasonal_end=date(2026, 6, 30), tags=["food", "history", "music"], rest_quality=4),
            Destination(name="Porto", cost_per_day=105, recommended_days=2, seasonal_start=date(2026, 4, 1), seasonal_end=date(2026, 6, 30), tags=["food", "history", "rest"], rest_quality=5),
            Destination(name="Madeira", cost_per_day=150, recommended_days=2, seasonal_start=date(2026, 5, 1), seasonal_end=date(2026, 9, 30), tags=["nature", "rest"], rest_quality=5),
            Destination(name="Madrid", cost_per_day=130, recommended_days=2, tags=["history", "music"], rest_quality=3),
        ],
    )
