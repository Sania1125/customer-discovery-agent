"""Typed boundaries for search, evidence and discovery results."""
from datetime import date, datetime
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SearchRequest(Record):
    problem: str = Field(min_length=5, max_length=2000)
    solution: str = Field(min_length=5, max_length=2000)
    city: str = Field(min_length=2, max_length=100)
    country: str = Field(min_length=2, max_length=100)
    industry: str = Field(default="", max_length=120)
    limit: int = Field(default=5, ge=3, le=20)
    language: Literal["English", "Roman Urdu"] = "English"


class Source(Record):
    url: str
    title: str
    snippet: str
    retrieved_at: datetime
    source_type: Literal["official", "directory", "review", "other", "sample"]
    published_at: date | None = None

    @field_validator("url")
    @classmethod
    def public_link(cls, value):
        url = urlsplit(value)
        if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password:
            raise ValueError("Expected a public HTTP(S) URL")
        return value


class Claim(Record):
    claim: str = Field(min_length=1, max_length=600)
    supporting_source_url: str
    quote_or_snippet: str = Field(min_length=1, max_length=1000)
    evidence_type: Literal["existence", "problem_signal", "fit_signal", "contact_channel"]
    confidence: float = Field(ge=0, le=1)
    contact_kind: Literal["form", "email", "phone", "whatsapp", "social"] | None = None


class Scores(Record):
    problem: int = Field(ge=0, le=100)
    fit: int = Field(ge=0, le=100)
    reachability: int = Field(ge=0, le=100)
    priority: int = Field(ge=0, le=100)
    strength: Literal["Strong", "Moderate", "Weak", "Insufficient"]


class Explanation(Record):
    why: str
    users: str
    approver: str
    question: str
    draft: str


class Lead(Record):
    id: str
    name: str
    location: str
    industry: str
    sources: list[Source] = Field(min_length=1)
    claims: list[Claim]
    sample: bool = False
    scores: Scores
    explanation: Explanation

    @model_validator(mode="after")
    def check_provenance(self):
        if any((source.source_type == "sample") != self.sample for source in self.sources):
            raise ValueError("Sample and live sources cannot be mixed")
        by_url = {source.url: source for source in self.sources}
        for claim in self.claims:
            source = by_url.get(claim.supporting_source_url)
            if source is None:
                raise ValueError("Every claim must cite a retrieved source")
            if claim.quote_or_snippet not in source.title and claim.quote_or_snippet not in source.snippet:
                raise ValueError("Every evidence quote must match retrieved text")
        return self
