"""Extract and verify entities using same-result name and city anchors."""

import json
import re
import unicodedata
from dataclasses import dataclass, field

from pydantic import BaseModel, ConfigDict, Field

from core.interpret import Interpretation
from core.llm_providers import LLMProvider, structured
from core.safety import UNTRUSTED_POLICY, external_data, public_url, suspicious
from core.search_providers import DIRECTORIES, SOCIAL, domain, on_domain
from schemas import SearchRequest, Source


class EntityHint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=3, max_length=100)
    url: str
    location_excerpt: str = Field(min_length=3, max_length=250)
    industry: str = Field(max_length=60)


class EntityBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entities: list[EntityHint] = Field(max_length=16)


@dataclass
class Candidate:
    name: str
    location: str
    industry: str
    location_excerpt: str
    anchor: Source
    sources: list[Source] = field(default_factory=list)


def normalized_name(name: str) -> str:
    tokens = re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", name).casefold())
    while len(tokens) > 1 and tokens[-1] in {"pvt", "private", "ltd", "limited", "llc", "inc"}:
        tokens.pop()
    return " ".join(tokens)


def phrase_in(phrase: str, text: str) -> bool:
    if not phrase.strip():
        return False
    return bool(re.search(r"(?<!\w)" + re.escape(phrase.strip()) + r"(?!\w)", text, re.I))


def fields(source: Source) -> tuple[str, str]:
    return source.title, source.snippet


def linked_name(name: str, source: Source) -> bool:
    return named_title(name, source.title)


def named_title(name: str, title: str) -> bool:
    if re.search(r"\b(?:top\s+\d+|list of|best\s+\d+|near|directory of)\b", title, re.I):
        return False
    match = re.match(r"^\W*" + re.escape(name.strip()) + r"(?!\w)", title.strip(), re.I)
    if not match:
        return False
    suffix = title.strip()[match.end():].lstrip()
    return not suffix or suffix[0] in "-–—,|(:•" or bool(
        re.match(r"(?:in|reviews?|official|contact|address|photos)\b", suffix, re.I)
    )


def city_verified(name: str, city: str, excerpt: str, source: Source) -> bool:
    if suspicious(" ".join((*fields(source), excerpt))):
        return False
    if not phrase_in(city, excerpt) or not linked_name(name, source):
        return False
    if not any(excerpt in value for value in fields(source)):
        return False
    city_term = r"(?<!\w)" + re.escape(city) + r"(?!\w)"
    # Use visible address context and reject location mentions about a different actor.
    unrelated = r"\b(?:near|outside|away from|road to|travel to|serv(?:e|es|ing)|from|customers? in|visitors? in|students? from)\s+(?:the\s+)?"
    if re.search(unrelated + city_term, excerpt, re.I):
        return False
    address_terms = r"(?:address|located|based|situated|branch|campus|office|street|road|avenue|block|sector|colony|town|phase|market|building|plaza)"
    if re.search(r"\b" + address_terms + r"\b[^.!?]{0,110}" + city_term, excerpt, re.I):
        return True
    title_location = (
        r"^\W*" + re.escape(name.strip()) + r"(?:\s*[,|–—(-]\s*|\s+in\s+|\s+)"
        + city_term + r"(?:\s*$|\s*[,|–—)\-])"
    )
    return bool(re.search(title_location, source.title, re.I) and excerpt in source.title)


_BUSINESS_PHONE = re.compile(
    r"\b(?:phone|tel|telephone|call|whatsapp)\s*[:.]?\s*(\+?[\d(][\d ().-]{6,20}\d)",
    re.I,
)


def phone_keys(source: Source) -> set[str]:
    numbers = set()
    for match in _BUSINESS_PHONE.finditer(source.snippet):
        digits = re.sub(r"\D", "", match[1])
        if 10 <= len(digits) <= 15:
            numbers.add(digits[-10:])
    return numbers


def attributable_domain(source: Source) -> str:
    host = domain(source.url)
    if on_domain(host, DIRECTORIES | SOCIAL) or source.source_type in {"review", "directory"}:
        return ""
    return host if source.source_type == "official" else ""


def mark_official(source: Source, name: str) -> Source:
    if source.source_type != "other":
        return source
    host = domain(source.url)
    if on_domain(host, DIRECTORIES | SOCIAL):
        return source
    generic = {"hostel", "hotel", "girls", "boys", "school", "college", "multan", "lahore", "islamabad"}
    distinctive = [token for token in normalized_name(name).split() if len(token) >= 3 and token not in generic]
    if distinctive and "".join(distinctive) == host.split(".")[0].replace("-", ""):
        return source.model_copy(update={"source_type": "official"})
    return source


def unique_sources(sources: list[Source]) -> list[Source]:
    ordered = sorted(
        sources, key=lambda item: (item.url, -len(item.snippet), item.snippet, item.title)
    )
    selected = {}
    for source in ordered:
        selected.setdefault(source.url, source)
    return list(selected.values())


def deduplicate(candidates: list[Candidate]) -> list[Candidate]:
    resolved: list[Candidate] = []
    for candidate in sorted(candidates, key=lambda row: (normalized_name(row.name), row.anchor.url)):
        current = candidate
        for other in resolved[:]:
            name_match = normalized_name(current.name) == normalized_name(other.name)
            hosts = {attributable_domain(item) for item in [current.anchor, *current.sources]} - {""}
            other_hosts = {attributable_domain(item) for item in [other.anchor, *other.sources]} - {""}
            phones = set().union(*(phone_keys(item) for item in [current.anchor, *current.sources]))
            other_phones = set().union(*(phone_keys(item) for item in [other.anchor, *other.sources]))
            common_tokens = set(normalized_name(current.name).split()) & set(normalized_name(other.name).split())
            specific_tokens = common_tokens - {"private", "hostel", "boys", "girls", "school", "college", "hotel"}
            if name_match or (specific_tokens and (hosts & other_hosts or phones & other_phones)):
                resolved.remove(other)
                other.sources = unique_sources([other.anchor, current.anchor, *other.sources, *current.sources])
                if other.industry == "Unverified industry":
                    other.industry = current.industry
                current = other
        resolved.append(current)
    return resolved


def source_pool(sources: list[Source]) -> list[Source]:
    return [
        source for source in sources
        if source.source_type != "sample" and public_url(source.url) and not suspicious(" ".join(fields(source)))
    ]


def resolve(
    request: SearchRequest, context: Interpretation, results: list[Source], llm: LLMProvider
) -> list[Candidate]:
    city_results = unique_sources([
        item for item in source_pool(results) if any(phrase_in(request.city, value) for value in fields(item))
    ])
    candidates = []
    for start in range(0, len(city_results), 14):
        batch = city_results[start:start + 14]
        lookup = {item.url: item for item in batch}
        output = structured(
            llm,
            EntityBatch,
            UNTRUSTED_POLICY + " Identify only named organizations plausible for the provided segments. "
            "Require a page dedicated to the named organization and a title or snippet that identifies "
            "its actual location in the target city. Do not use mere proximity, customer whereabouts, "
            "travel or remote service territories as evidence of location. Copy the exact business name "
            "from the start of the title, the exact cited URL, and an exact contiguous location phrase. "
            "Supply a short exact industry noun from that result or the empty string. Omit ambiguous rows.",
            json.dumps({"target_city": request.city, "target_country": request.country, "segments": context.segments})
            + "\n" + external_data(batch),
        )
        for hint in output.entities:
            source = lookup.get(hint.url)
            if not source or not city_verified(hint.name, request.city, hint.location_excerpt, source):
                continue
            source = mark_official(source, hint.name)
            industry = hint.industry if any(phrase_in(hint.industry, value) for value in fields(source)) else ""
            candidates.append(Candidate(
                name=hint.name,
                location=request.city,
                location_excerpt=hint.location_excerpt,
                industry=industry or "Unverified industry",
                anchor=source,
                sources=[source],
            ))
    return deduplicate(candidates)
