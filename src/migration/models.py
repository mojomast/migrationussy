"""Pydantic models for Migration's flock planner."""
from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator


class DateWindow(BaseModel):
    """Inclusive availability window for a traveler or destination."""

    start: date
    end: date

    @model_validator(mode="after")
    def validate_order(self) -> "DateWindow":
        if self.end < self.start:
            raise ValueError("end date must be on or after start date")
        return self

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def overlap(self, other: "DateWindow") -> "DateWindow | None":
        start = max(self.start, other.start)
        end = min(self.end, other.end)
        if end < start:
            return None
        return DateWindow(start=start, end=end)


class Traveler(BaseModel):
    """A traveler represented as a migratory bird profile."""

    name: str = Field(..., min_length=1, max_length=80)
    destinations: list[str] = Field(default_factory=list, description="Ranked magnetic wishlist")
    budget: float = Field(..., ge=0, description="Total trip budget")
    energy: int = Field(3, ge=1, le=5, description="1 is low energy, 5 is high energy")
    interests: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    availability: DateWindow
    join_date: date | None = None
    leave_date: date | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        return value.strip()

    @field_validator("destinations", "interests", "constraints", mode="before")
    @classmethod
    def split_text_lists(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            pieces = value.replace("\n", ",").split(",")
        else:
            pieces = value
        return [str(item).strip() for item in pieces if str(item).strip()]

    @model_validator(mode="after")
    def normalize_partial_migration(self) -> "Traveler":
        if self.join_date and self.join_date < self.availability.start:
            raise ValueError("join date cannot be before availability starts")
        if self.leave_date and self.leave_date > self.availability.end:
            raise ValueError("leave date cannot be after availability ends")
        if self.join_date and self.leave_date and self.leave_date < self.join_date:
            raise ValueError("leave date must be on or after join date")
        return self

    @property
    def active_window(self) -> DateWindow:
        return DateWindow(
            start=self.join_date or self.availability.start,
            end=self.leave_date or self.availability.end,
        )

    @property
    def is_partial_migrant(self) -> bool:
        return self.join_date is not None or self.leave_date is not None


class Destination(BaseModel):
    """A candidate stop on the flock flyway."""

    name: str = Field(..., min_length=1, max_length=120)
    cost_per_day: float = Field(100, ge=0)
    recommended_days: int = Field(2, ge=1, le=14)
    seasonal_start: date | None = None
    seasonal_end: date | None = None
    tags: list[str] = Field(default_factory=list)
    rest_quality: int = Field(3, ge=1, le=5)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        return value.strip()

    @field_validator("tags", mode="before")
    @classmethod
    def split_tags(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            pieces = value.replace("\n", ",").split(",")
        else:
            pieces = value
        return [str(item).strip().lower() for item in pieces if str(item).strip()]

    @model_validator(mode="after")
    def validate_season(self) -> "Destination":
        if (self.seasonal_start is None) != (self.seasonal_end is None):
            raise ValueError("seasonal_start and seasonal_end must be supplied together")
        if self.seasonal_start and self.seasonal_end and self.seasonal_end < self.seasonal_start:
            raise ValueError("seasonal_end must be on or after seasonal_start")
        return self

    @property
    def seasonal_window(self) -> DateWindow | None:
        if self.seasonal_start and self.seasonal_end:
            return DateWindow(start=self.seasonal_start, end=self.seasonal_end)
        return None


class PlanRequest(BaseModel):
    """Complete input for generating a flock travel plan."""

    travelers: list[Traveler] = Field(..., min_length=1)
    destinations: list[Destination] = Field(..., min_length=1)
    trip_start: date
    trip_end: date
    budget_buffer: float = Field(0.1, ge=0, le=0.9)

    @model_validator(mode="after")
    def validate_trip_dates(self) -> "PlanRequest":
        if self.trip_end < self.trip_start:
            raise ValueError("trip_end must be on or after trip_start")
        return self

    @property
    def trip_window(self) -> DateWindow:
        return DateWindow(start=self.trip_start, end=self.trip_end)


class Stopover(BaseModel):
    destination: str
    start: date
    end: date
    nights: int
    leader: str
    alignment_score: float
    rest_day: bool
    notes: list[str] = Field(default_factory=list)
    active_travelers: list[str] = Field(default_factory=list)


class PlanSummary(BaseModel):
    flyway: list[str]
    stopovers: list[Stopover]
    leadership_rotation: dict[str, list[str]]
    partial_migrations: dict[str, str]
    readiness_score: float
    fairness_score: float
    alignment_score: float
    estimated_total_cost: float
    budget_status: str
    zugunruhe_countdown_days: int
    itinerary_markdown: str
    warnings: list[str] = Field(default_factory=list)
