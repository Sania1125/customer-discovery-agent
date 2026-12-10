"""Key-free discovery from named OpenStreetMap features within an administrative area."""
import hashlib
import re
import threading
import time
from datetime import datetime, timezone

import requests

from core.explain import ExplanationChoice, build_explanation
from core.llm_providers import ProviderError
from core.resolve import normalized_name
from core.safety import suspicious
from core.scoring import rank, score
from schemas import Claim, Lead, Source

CATEGORIES = {
    "Hostels": (("tourism", "hostel"), ("building", "dormitory"), ("amenity", "student_accommodation")),
    "Pharmacies": (("amenity", "pharmacy"), ("shop", "chemist")),
    "Schools and colleges": (("amenity", "school"), ("amenity", "college"), ("amenity", "university")),
    "Restaurants and cafés": (("amenity", "restaurant"), ("amenity", "cafe"), ("amenity", "fast_food")),
    "Hotels": (("tourism", "hotel"), ("tourism", "guest_house")),
    "Clinics and hospitals": (("amenity", "clinic"), ("amenity", "hospital"), ("healthcare", "clinic")),
    "Retail and supermarkets": (("shop", "supermarket"), ("shop", "convenience"), ("shop", "department_store")),
    "Warehouses": (("building", "warehouse"), ("industrial", "warehouse")),
}
GEOCODER = "https://nominatim.openstreetmap.org/search"
MAP_ENDPOINTS = ("https://overpass.private.coffee/api/interpreter", "https://overpass-api.de/api/interpreter")
HEADERS = {"User-Agent": "CustomerDiscoveryAgent/1.0 (+https://github.com/Sania1125/customer-discovery-agent)"}
_geocode_lock = threading.Lock()


def get_json(url, params, timeout):
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError):
        raise ProviderError("The public map service could not respond. Try again shortly.") from None


def boundary(city, country):
    if (city.casefold(), country.casefold()) == ("multan", "pakistan"):
        return 16117504, "Multan City Tehsil, Pakistan"
    with _geocode_lock:
        results = get_json(GEOCODER, {
            "city": city, "country": country, "format": "jsonv2", "limit": 8,
        }, timeout=(4, 12))
        time.sleep(1)
    if isinstance(results, list):
        for item in results:
            if (item.get("osm_type") == "relation"
                    and item.get("category") == "boundary"
                    and item.get("type") == "administrative"
                    and item.get("name", "").casefold() == city.casefold()
                    and item.get("display_name", "").split(",")[-1].strip().casefold() == country.casefold()
                    and isinstance(item.get("osm_id"), int)):
                return item["osm_id"], item["display_name"]
    raise ProviderError("A matching administrative boundary could not be verified. Check the city and country spelling.")


def query_map(relation_id, category):
    clauses = "".join(f'nwr(area.place)["{key}"="{value}"]["name"];' for key, value in CATEGORIES[category])
    query = f"[out:json][timeout:24];area({3600000000 + relation_id})->.place;({clauses});out tags 130;"
    for endpoint in MAP_ENDPOINTS:
        try:
            body = get_json(endpoint, {"data": query}, timeout=(5, 32))
            if isinstance(body, dict) and isinstance(body.get("elements"), list) and not body.get("remark"):
                return body["elements"]
        except ProviderError:
            continue
    raise ProviderError("The public map providers are busy or unavailable. Try again shortly.")


def map_leads(request, category, relation_id, area_label, records, retrieved_at=None):
    now = retrieved_at or datetime.now(timezone.utc)
    leads = []
    seen = set()
    for element in sorted(records, key=lambda item: (
        str(item.get("tags", {}).get("name", "")).casefold(), str(item.get("type")), str(item.get("id"))
    )):
        tags = element.get("tags") or {}
        name = tags.get("name", "").strip()
        kind, element_id = element.get("type"), element.get("id")
        match = next(((key, value) for key, value in CATEGORIES[category] if tags.get(key) == value), None)
        if (not name or not match or len(name) > 160 or suspicious(name)
                or kind not in {"node", "way", "relation"}
                or not isinstance(element_id, int) or element_id <= 0):
            continue
        name_key = normalized_name(name)
        if name_key in seen:
            continue
        seen.add(name_key)
        url = f"https://www.openstreetmap.org/{kind}/{element_id}"
        key, value = match
        excerpt = f"OpenStreetMap tag {key}={value}"
        pieces = [f"Mapped name: {name}", excerpt, f"Search boundary: {area_label}"]
        claims = [
            Claim(claim=f"The map lists this named feature under {category} within the search boundary.",
                  supporting_source_url=url, quote_or_snippet=excerpt, evidence_type="existence", confidence=1),
            Claim(claim=f"Mapped category matches the selected industry, {category}.",
                  supporting_source_url=url, quote_or_snippet=excerpt, evidence_type="fit_signal", confidence=1),
        ]
        phone = tags.get("contact:phone", "").strip()
        if re.fullmatch(r"\+?[0-9 ()-]{8,24}", phone) and len(re.sub(r"\D", "", phone)) >= 8:
            contact = f"Business listing contact:phone={phone}"
            pieces.append(contact)
            claims.append(Claim(claim=contact, supporting_source_url=url, quote_or_snippet=contact,
                                evidence_type="contact_channel", confidence=1, contact_kind="phone"))
        source = Source(url=url, title=name, snippet="\n".join(pieces), retrieved_at=now, source_type="directory")
        identity = hashlib.sha256(f"osm|{relation_id}|{name_key}".encode()).hexdigest()[:24]
        leads.append(Lead(
            id=identity, name=name, location=area_label, industry=category, sources=[source], claims=claims,
            scores=score(claims, [source]),
            explanation=build_explanation(request, claims, ExplanationChoice(roles="owner", question="workflow")),
        ))
    return rank(leads)[:request.limit]
