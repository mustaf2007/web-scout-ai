from __future__ import annotations
from pydantic import BaseModel, Field, field_validator


class CrawlConfig(BaseModel):
    max_pages: int = Field(default=10, ge=1, le=50)
    max_depth: int = Field(default=1, ge=0, le=3)
    delay_seconds: float = Field(default=1.0, ge=0.5, le=10.0)
    timeout_seconds: float = Field(default=15.0, ge=3.0, le=45.0)
    max_response_bytes: int = Field(default=2_000_000, ge=10_000, le=5_000_000)
    obey_robots: bool = True
    same_host_only: bool = True
    discovery_mode: str = Field(default="relevant", pattern="^(seed_only|relevant|broad)$")


class ExtractionPlan(BaseModel):
    goal: str = "Extract useful public-page information"
    fields: list[str] = Field(default_factory=lambda: ["title", "description", "headings", "text"])
    css_selectors: dict[str, str] = Field(default_factory=dict)
    goal_terms: list[str] = Field(default_factory=list)

    @field_validator("fields")
    @classmethod
    def validate_fields(cls, values: list[str]) -> list[str]:
        allowed = {"title", "description", "headings", "text", "links", "tables", "canonical", "meta"}
        cleaned = list(dict.fromkeys(v for v in values if v in allowed))
        return cleaned or ["title", "text"]
