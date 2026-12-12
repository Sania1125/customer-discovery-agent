"""Find sourced business listings with bounded Serper queries and no LLM."""

from hashlib import sha256
import re

from core.evidence import candidate_sources, validate_claims
from core.explain import build_explanation, ExplanationChoice
from core.llm_providers import ProviderError
from core.map_discovery import CATEGORY_WORDS, infer_categories
from core.operating_status import source_marks_closed
from core.resolve import (
    Candidate, city_verified, deduplicate, fields, mark_official,
    normalized_name, source_pool,
)
from core.scoring import rank, score
from schemas import Claim, Lead

_MULTI_LISTING = re.compile(
    r"\b(?:best|top|list|directory|results|near me|find|compare|their)\b|^\d+\s", re.I
)
_TITLE_SEPARATOR = re.compile(r"\s+(?:[-–—]|\|)\s+|\s*[,|:]\s*")


def discover_with_serper(request, search, progress=lambda _message: None):
    industries = [request.industry] if request.industry else infer_categories(request.problem, request.solution)
    if not industries:
        return [], ["Enter a target industry to tell Live search what kind of business to look for."]

    available = []
    candidates = []
    errors = []
    query_count = 0
    city = request.city.replace('"', "")
    location = f'"{city}" {request.country}'
    progress("Searching public listings with Serper")
    for industry in industries[:3]:
        search_term = industry
        if industry == "Hostels":
            search_term = "student hostel"
        for suffix in ("address", "contact"):
            query_count += 1
            try:
                results = source_pool(search.search(f"{search_term} {location} {suffix}"))
            except ProviderError as exc:
                errors.append(str(exc))
                continue
            available.extend(results)
            singular = industry.removesuffix("s")
            pattern = CATEGORY_WORDS.get(industry, "|".join(map(re.escape, (industry, singular))))
            for source in results:
                name = _TITLE_SEPARATOR.split(source.title, maxsplit=1)[0].strip()
                name = re.split(r"\s+in\s+" + re.escape(request.city) + r"\b", name, maxsplit=1, flags=re.I)[0].strip()
                if not (3 <= len(name) <= 100) or _MULTI_LISTING.search(name):
                    continue
                if normalized_name(name) in {normalized_name(industry), normalized_name(singular)}:
                    continue
                if not any(re.search(rf"\b(?:{pattern})\b", text, re.I) for text in fields(source)):
                    continue
                excerpt = next((text for text in fields(source) if city_verified(name, request.city, text, source)), None)
                if excerpt:
                    anchor = mark_official(source, name)
                    candidates.append(Candidate(name, request.city, industry, excerpt, anchor, [anchor]))

    if len(errors) == query_count:
        raise ProviderError(errors[0])
    progress("Checking business names and city references")

    leads = []
    for candidate in deduplicate(candidates):
        sources = candidate_sources(candidate, request, available)
        if any(source_marks_closed(candidate.name, source) for source in sources):
            continue
        excerpt = candidate.location_excerpt[:600].strip()
        claims = validate_claims([Claim(
            claim=excerpt, quote_or_snippet=excerpt,
            evidence_type="existence", supporting_source_url=candidate.anchor.url, confidence=1,
        )], sources)
        if not claims:
            continue
        identity = "|".join((normalized_name(candidate.name), request.city.casefold(), request.country.casefold()))
        leads.append(Lead(
            id=sha256(identity.encode()).hexdigest()[:24], name=candidate.name,
            location=f"{request.city}, {request.country}", industry=candidate.industry,
            sources=sources, claims=claims, scores=score(claims, sources),
            explanation=build_explanation(request, claims, ExplanationChoice(roles="owner", question="workflow")),
        ))

    warnings = ["Some Serper queries did not finish. " + error for error in sorted(set(errors))]
    return rank(leads)[:request.limit], warnings
