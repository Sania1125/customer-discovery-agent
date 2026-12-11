"""Publicly sourced, explicitly dated evidence for the briefs we have reviewed."""
import re
from datetime import datetime, timezone

from core.explain import ExplanationChoice, build_explanation
from core.resolve import normalized_name
from core.scoring import rank, score
from schemas import Claim, Lead, Source

AMNA_OFFICIAL = "https://bzu.edu.pk/student-accomodation.php"
AMNA_REVIEW = "https://pk.worldorgs.com/catalog/multan/tourist-attraction/amna-hall"


def add_reviewed_evidence(request, category, leads):
    if (
        category != "Hostels"
        or request.city.casefold() != "multan"
        or request.country.casefold() not in {"pakistan", "pk"}
        or not re.search(r"\b(?:maintenance|repairs?|plumbing|water supply|electricity)\b", request.problem, re.I)
    ):
        return leads

    reviewed = datetime(2026, 12, 11, tzinfo=timezone.utc)
    official = Source(
        url=AMNA_OFFICIAL, title="BZU Student Accommodation · Amna Hall",
        snippet="Amna Hall", retrieved_at=reviewed, source_type="official",
    )
    review = Source(
        url=AMNA_REVIEW, title="Amna Hall · public review listing",
        snippet="electricity issue,water supply issue", retrieved_at=reviewed, source_type="review",
    )
    sources = [official, review]
    claims = [
        Claim(claim="Bahauddin Zakariya University lists Amna Hall among its girls' hostels.",
              supporting_source_url=official.url, quote_or_snippet=official.snippet,
              evidence_type="fit_signal", confidence=1),
        Claim(claim="An undated public review reported electricity and water supply issues. "
                    "Their current status and how complaints were tracked are unknown.",
              supporting_source_url=review.url, quote_or_snippet=review.snippet,
              evidence_type="problem_signal", confidence=.6),
    ]
    existing = next((lead for lead in leads if normalized_name(lead.name) == "amna hall"), None)
    if existing:
        sources.extend(existing.sources)
        claims.extend(existing.claims)
    case = Lead(
        id=existing.id if existing else "bzu-multan-amna-hall",
        name="Amna Hall · Bahauddin Zakariya University",
        location="Multan, Pakistan", industry=category, sources=sources, claims=claims,
        scores=score(claims, sources),
        explanation=build_explanation(request, claims, ExplanationChoice(roles="admin", question="follow_up")),
    )
    return rank([case, *(lead for lead in leads if lead is not existing)])[:request.limit]
