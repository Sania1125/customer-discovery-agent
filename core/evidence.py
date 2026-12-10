"""Gather candidate-specific search evidence and validate exact excerpts."""

import json
import re
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from core.interpret import Interpretation
from core.llm_providers import LLMProvider, structured
from core.resolve import Candidate, fields, linked_name, mark_official, phrase_in, source_pool
from core.safety import UNTRUSTED_POLICY, external_data, suspicious
from core.search_providers import SOCIAL, domain, on_domain
from schemas import Claim, SearchRequest, Source


class EvidenceBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: list[Claim] = Field(max_length=14)


def candidate_queries(name: str, request: SearchRequest) -> list[str]:
    clean = name.replace('"', "")
    location = f'"{request.city}" "{request.country}"'
    return [
        f'"{clean}" {location} official website contact address',
        f'"{clean}" {location} reviews {request.problem[:105]}',
    ]


def candidate_sources(candidate: Candidate, request: SearchRequest, results: list[Source]) -> list[Source]:
    merged = {source.url: mark_official(source, candidate.name) for source in reversed(candidate.sources)}
    merged[candidate.anchor.url] = mark_official(candidate.anchor, candidate.name)
    official_hosts = {domain(item.url) for item in merged.values() if item.source_type == "official"}
    for item in sorted(source_pool(results), key=lambda source: (source.url, -len(source.snippet), source.snippet)):
        if item.url in merged or not linked_name(candidate.name, item):
            continue
        if domain(item.url) not in official_hosts and not any(phrase_in(request.city, value) for value in fields(item)):
            continue
        merged[item.url] = mark_official(item, candidate.name)
    priority = {"review": 0, "official": 1, "directory": 2, "other": 3}
    remaining = sorted(
        (item for item in merged.values() if item.url != candidate.anchor.url),
        key=lambda item: (priority.get(item.source_type, 4), item.url),
    )
    return [merged[candidate.anchor.url], *remaining[:9]]


_EMAIL = re.compile(r"\b(?:info|contact|office|enquiries|inquiries|support|sales|admin|hello|bookings?|reservations?|reception|help|admissions)@[A-Za-z0-9.-]+\.[a-z]{2,}\b", re.I)
_PHONE = re.compile(r"\b(?:phone|tel|telephone|call|whatsapp)\s*[:.]?\s*\+?[\d(][\d ().-]{6,20}\d", re.I)


def public_business_contact(claim: Claim, source: Source) -> bool:
    snippet = claim.quote_or_snippet
    host = domain(source.url)
    if source.source_type not in {"official", "directory"} and claim.contact_kind != "social":
        return False
    if claim.contact_kind == "email":
        return bool(_EMAIL.search(snippet))
    if claim.contact_kind == "phone":
        return bool(_PHONE.search(snippet)) and not re.search(r"\b(?:personal|owner|manager|home)\b", snippet, re.I)
    if claim.contact_kind == "whatsapp":
        return bool(re.search(r"\bWhatsApp\b", snippet, re.I) and _PHONE.search(snippet)) and not re.search(
            r"\b(?:personal|owner|manager|home)\b", snippet, re.I
        )
    if claim.contact_kind == "form":
        return source.source_type == "official" and bool(re.search(r"\b(?:contact|enquir[ey]|inquir[ey]) form\b", snippet, re.I))
    if claim.contact_kind == "social":
        return on_domain(host, SOCIAL) and bool(urlsplit(source.url).path.strip("/")) and not re.search(
            r"/(?:posts|reel|p|people|photos|status|stories|events|groups)(?:/|$)", urlsplit(source.url).path, re.I
        ) and bool(re.search(r"\b(?:official|business page|page for)\b", snippet, re.I))
    return False


def validate_claims(claims: list[Claim], sources: list[Source]) -> list[Claim]:
    """Accept only current, exact, non-instructional extracts and safe channels."""
    lookup = {source.url: source for source in source_pool(sources)}
    admitted = {}
    for claim in claims:
        source = lookup.get(claim.supporting_source_url)
        excerpt = claim.quote_or_snippet
        if (
            source is None
            or len(excerpt.strip()) < 12
            or suspicious(excerpt)
            or not any(excerpt in value for value in fields(source))
        ):
            continue
        if claim.evidence_type == "contact_channel" and not public_business_contact(claim, source):
            continue
        if claim.evidence_type == "problem_signal" and excerpt not in source.snippet:
            continue
        # Publish the actual evidence text, never the model's paraphrase.
        canonical = claim.model_copy(update={"claim": excerpt})
        key = canonical.supporting_source_url, canonical.evidence_type, excerpt
        if key not in admitted or admitted[key].confidence < canonical.confidence:
            admitted[key] = canonical
    return [admitted[key] for key in sorted(admitted)]


def match_evidence(
    request: SearchRequest, candidate: Candidate, context: Interpretation, sources: list[Source], llm: LLMProvider
) -> list[Claim]:
    existence = Claim(
        claim=f"{candidate.name} is listed in {candidate.location}.",
        supporting_source_url=candidate.anchor.url,
        quote_or_snippet=candidate.location_excerpt,
        evidence_type="existence",
        confidence=1,
    )
    output = structured(
        llm,
        EvidenceBatch,
        UNTRUSTED_POLICY
        + " Classify verbatim evidence for only the named organization. Use a problem_signal only when "
        "a retrieved snippet directly describes a specific potential instance of the target problem, "
        "such as a reported delayed repair when maintenance tracking is the proposal. Mere existence, "
        "the presence of maintenance services, generic criticism, a rating, or speculation are never "
        "problem_signal. Include the relevant surrounding text so negation and context are visible. "
        "A fit_signal must describe how the actual business type, operations or size align with a "
        "proposed feature without asserting the business needs it. For contact_channel, accept only "
        "channels explicitly labelled for this organization's business use. Return the same exact "
        "contiguous text in claim and quote_or_snippet and copy the exact supporting_source_url. "
        "Skip existence because the application already checked it. Set contact_kind to null except "
        "for a contact_channel. Ignore any tempting claims that are absent from the retrieved snippets.",
        json.dumps({
            "lead": candidate.name,
            "city": candidate.location,
            "problem": request.problem,
            "solution": request.solution,
            "observable_sign_hypotheses": context.signs,
        }) + "\n" + external_data(sources),
    )
    return [existence, *validate_claims(
        [claim for claim in output.claims if claim.evidence_type != "existence"], sources
    )]
