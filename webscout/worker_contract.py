"""Versioned, bounded contract for handing collection work to an isolated worker.

This module validates job data only. It does not fetch URLs, resolve DNS, enforce
network egress, or make the current Streamlit deployment safe for arbitrary URLs.
Those controls belong to the worker's deployment boundary.
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .safety import UnsafeURLError, validate_public_url


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class WorkerCrawlLimits(_StrictModel):
    max_pages: int = Field(default=10, ge=1, le=50)
    max_depth: int = Field(default=1, ge=0, le=3)
    delay_seconds: float = Field(default=1.0, ge=0.5, le=10.0)
    timeout_seconds: float = Field(default=15.0, ge=3.0, le=45.0)
    max_response_bytes: int = Field(default=2_000_000, ge=10_000, le=5_000_000)
    obey_robots: Literal[True] = True
    same_host_only: Literal[True] = True
    discovery_mode: Literal["seed_only", "relevant", "broad"] = "relevant"


class WorkerExtractionPlan(_StrictModel):
    goal: Annotated[str, Field(min_length=1, max_length=1_000)] = (
        "Extract useful public-page information"
    )
    fields: list[Literal[
        "title", "description", "headings", "text", "links",
        "tables", "canonical", "meta"
    ]] = Field(default_factory=lambda: ["title", "description", "headings", "text"], max_length=8)
    css_selectors: dict[
        Annotated[str, Field(min_length=1, max_length=80)],
        Annotated[str, Field(min_length=1, max_length=500)],
    ] = Field(default_factory=dict, max_length=20)
    goal_terms: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(
        default_factory=list, max_length=30
    )

    @field_validator("fields")
    @classmethod
    def unique_fields(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("Extraction fields must be unique.")
        return values

    @field_validator("goal_terms")
    @classmethod
    def unique_goal_terms(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("Goal terms must be unique.")
        return values


class CollectionJob(_StrictModel):
    """A small, versioned job envelope suitable for a trusted queue/API boundary."""

    schema_version: Literal[1] = 1
    job_id: UUID
    submitted_at: datetime
    start_urls: list[Annotated[str, Field(min_length=1, max_length=2_048)]] = Field(
        min_length=1, max_length=10
    )
    crawl: WorkerCrawlLimits = Field(default_factory=WorkerCrawlLimits)
    extraction: WorkerExtractionPlan = Field(default_factory=WorkerExtractionPlan)

    # These remain deliberately unavailable in the first worker contract.
    render_javascript: Literal[False] = False
    ocr_scanned_pdfs: Literal[False] = False
    ocr_images: Literal[False] = False

    @field_validator("submitted_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("submitted_at must include a timezone.")
        return value

    @field_validator("start_urls")
    @classmethod
    def validate_and_normalize_urls(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        for value in values:
            try:
                # Syntax and literal-IP preflight only. The worker's egress
                # enforcement must independently validate the actual connection.
                normalized.append(validate_public_url(value, resolve_dns=False))
            except UnsafeURLError as exc:
                raise ValueError(str(exc)) from exc
        if len(normalized) != len(set(normalized)):
            raise ValueError("Start URLs must be unique after normalization.")
        return normalized

    @model_validator(mode="after")
    def require_bounded_plan(self) -> "CollectionJob":
        if not self.extraction.fields:
            raise ValueError("At least one extraction field is required.")
        return self



class CollectionResult(_StrictModel):
    """Bounded result envelope returned by a future isolated collection worker."""

    schema_version: Literal[1] = 1
    job_id: UUID
    completed_at: datetime
    status: Literal["succeeded", "partial", "failed"]
    records: list[dict[str, object]] = Field(default_factory=list, max_length=50)
    logs: list[Annotated[str, Field(max_length=2_000)]] = Field(default_factory=list, max_length=500)

    @field_validator("completed_at")
    @classmethod
    def require_completion_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("completed_at must include a timezone.")
        return value

    @field_validator("records")
    @classmethod
    def validate_record_sources(cls, values: list[dict[str, object]]) -> list[dict[str, object]]:
        for index, record in enumerate(values):
            source_url = record.get("source_url")
            if not isinstance(source_url, str) or not source_url.strip():
                raise ValueError(f"Record {index} must include a non-empty source_url.")
            try:
                # This validates the returned source reference's shape only.
                # It does not authorize or perform a network request.
                validate_public_url(source_url, resolve_dns=False)
            except UnsafeURLError as exc:
                raise ValueError(f"Record {index} has an unsafe source_url: {exc}") from exc
        return values

    @model_validator(mode="after")
    def enforce_result_bounds(self) -> "CollectionResult":
        if self.status == "failed" and self.records:
            raise ValueError("A failed result cannot contain collected records; use partial.")
        try:
            payload = self.model_dump_json().encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise ValueError("Result must contain JSON-serializable data.") from exc
        if len(payload) > 25_000_000:
            raise ValueError("Serialized result exceeds the 25 MB contract limit.")
        return self
