"""Key-free discovery from named OpenStreetMap features within an administrative area."""
import hashlib
import re
import threading
import time
from datetime import datetime, timezone

import requests

from core.explain import ExplanationChoice, build_explanation
from core.industries import CATEGORIES, mapped_tags, overpass_filters
from core.llm_providers import ProviderError
from core.operating_status import inactive_map_feature
from core.resolve import normalized_name
from core.safety import suspicious
from core.scoring import rank, score
from schemas import Claim, Lead, Source

CATEGORY_WORDS = {
    "Hostels": r"hostels?|dormitor(?:y|ies)|student accommodation",
    "Pharmacies": r"pharmac(?:y|ies|ists?)|chemists?|medical stores?",
    "Schools and colleges": r"schools?|colleges?|universit(?:y|ies)",
    "Restaurants and cafés": r"restaurants?|caf[eé]s?|eateries|food outlets?",
    "Hotels": r"hotels?|guest houses?",
    "Clinics and hospitals": r"clinics?|hospitals?",
    "Retail and supermarkets": r"retail(?:ers?)?|supermarkets?|grocery stores?",
    "Warehouses": r"warehous(?:e|es|ing)|distribution cent(?:er|re)s?",
    "Agriculture and farm supplies": r"agriculture|farm supplies|agricultural supplies|seed dealers?",
    "Auto dealers and workshops": r"auto workshops?|car repairs?|mechanics?|car dealers?",
    "Bakeries, sweets and groceries": r"baker(?:y|ies)|sweet shops?|butcher shops?",
    "Banks and money services": r"banks?|money exchang(?:e|ers?)",
    "Beauty salons and barbers": r"salons?|barbers?|hairdressers?",
    "Books, stationery and printing": r"stationery|bookshops?|printing presses?",
    "Caterers and event venues": r"caterers?|banquet halls?|event venues?",
    "Clothing, textiles and footwear": r"clothing stores?|tailors?|shoe shops?|fabric shops?",
    "Construction and building supplies": r"construction companies|building supplies|hardware stores?",
    "Courier, freight and logistics": r"couriers?|logistics companies|freight forwarders?",
    "Dentists, laboratories and optical care": r"dentists?|dental practices?|diagnostic laborator(?:y|ies)|opticians?",
    "Electronics, computers and phones": r"electronics stores?|mobile phone shops?|computer shops?",
    "Engineering and technical services": r"engineering firms?|surveyors?",
    "Factories and manufacturers": r"factor(?:y|ies)|manufacturers?|textile mills?",
    "Fitness, sports and recreation": r"gyms?|fitness cent(?:er|re)s?|sports clubs?",
    "Fuel stations and energy": r"petrol pumps?|fuel stations?|energy suppliers?",
    "Furniture and home furnishings": r"furniture shops?|carpenters?|upholsterers?",
    "Insurance agencies": r"insurance",
    "IT, software and telecommunications": r"software houses?|it firms?|telecom(?:munications)?",
    "Jewellery, watches and gifts": r"jewell?ers?|jewell?ery shops?|gift shops?|florists?",
    "Laundry and cleaning services": r"laundr(?:y|ies)|dry clean(?:ers?|ing)",
    "Legal and accounting services": r"law firms?|lawyers?|accounting firms?|accountants?",
    "Marketing, media and creative services": r"marketing agenc(?:y|ies)|advertising agenc(?:y|ies)|photographers?",
    "Pet shops and veterinary services": r"pet shops?|veterinar(?:y|ians?)|vets?",
    "Real estate and property services": r"real estate|property agents?",
    "Repair workshops and trades": r"appliance repairs?|locksmiths?",
    "Travel agencies and tour operators": r"travel agenc(?:y|ies)|tour operators?",
    "Wholesale and markets": r"wholesal(?:e|ers?)|wholesale markets?",
}


# Workflows imply possible markets even when the brief names no industry.
WORKFLOW_INDUSTRIES = (
    (r"stock[ -]?outs?|out of stock|inventor(?:y|ies)|reorder|stock levels?|stock management",
     ("Retail and supermarkets", "Pharmacies", "Wholesale and markets", "Warehouses"),
     "identify stock that is running low before orders or sales are missed"),
    (r"queues?|waiting times?|long waits?|wait(?:ing)? too long|token systems?",
     ("Clinics and hospitals", "Banks and money services", "Restaurants and cafés"),
     "reduce waiting time and give people clearer status updates"),
    (r"appointments?|no[- ]shows?|book(?:ing|ed) slots?|scheduling clients?",
     ("Clinics and hospitals", "Beauty salons and barbers", "Dentists, laboratories and optical care"),
     "prevent missed bookings and make changes easier to record"),
    (r"maintenance complaints?|maintenance requests?|room repairs?|tenant complaints?",
     ("Hostels", "Hotels", "Real estate and property services"),
     "capture repair requests, assign responsibility, and follow repairs to resolution"),
    (r"parcel tracking|shipment tracking|delivery delays?|dispatch|last[- ]mile",
     ("Courier, freight and logistics", "Wholesale and markets", "Warehouses"),
     "make delivery status visible and give staff earlier notice of delays"),
    (r"purchase orders?|vendor invoices?|supplier payments?|accounts payable",
     ("Factories and manufacturers", "Wholesale and markets", "Retail and supermarkets"),
     "keep supplier bills, approvals, and payment deadlines visible"),
    (r"customer complaints?|complaint tracking|customer feedback|service requests?",
     ("Retail and supermarkets", "Restaurants and cafés", "Hotels"),
     "capture service issues and track who is responsible for resolving them"),
    (r"student attendance|parent communication|admissions|fee collection",
     ("Schools and colleges", "Hostels", "Fitness, sports and recreation"),
     "keep attendance, admissions, or fee records current so staff can follow up"),
    (r"room booking|room availability|reservations?|booking cancellations?",
     ("Hotels", "Hostels", "Travel agencies and tour operators"),
     "keep availability and booking changes in sync to avoid scheduling conflicts"),
    (r"menu|table bookings?|food orders?|kitchen orders?",
     ("Restaurants and cafés", "Caterers and event venues", "Bakeries, sweets and groceries"),
     "record customer choices accurately and pass confirmed orders to staff"),
    (r"production downtime|machine breakdowns?|equipment maintenance|production scheduling",
     ("Factories and manufacturers", "Engineering and technical services", "Auto dealers and workshops"),
     "spot maintenance needs earlier and track interruptions to planned work"),
    (r"missed calls?|follow[- ]up|miss(?:ed|ing) leads?|lead tracking",
     ("Real estate and property services", "Auto dealers and workshops", "Insurance agencies"),
     "record each inquiry and make the next follow-up visible"),
    (r"manual billing|point of sale|digital receipts?|sales reporting|sales records?|cash reconciliation",
     ("Retail and supermarkets", "Pharmacies", "Restaurants and cafés"),
     "capture transactions and make totals easier to reconcile"),
    (r"paperwork|paper forms?|paper records?|register books?|data entry|spreadsheets?|records? (?:get|are) lost",
     ("Schools and colleges", "Clinics and hospitals", "Retail and supermarkets"),
     "find and update records that staff currently keep across paper forms or spreadsheets"),
    (r"website|online presence|online orders?|sell online|digital catalog(?:ue)?|product catalog(?:ue)?",
     ("Retail and supermarkets", "Clothing, textiles and footwear", "Restaurants and cafés"),
     "publish current offerings and capture customer requests online"),
    (r"promotion|advertis(?:e|ing)|marketing|loyalty|repeat customers?|customer retention|low sales",
     ("Retail and supermarkets", "Restaurants and cafés", "Beauty salons and barbers"),
     "measure which promotions bring inquiries or repeat business"),
    (r"schedule shifts?|shift scheduling|staff attendance|payroll|timesheets?",
     ("Factories and manufacturers", "Restaurants and cafés", "Retail and supermarkets"),
     "keep shifts and attendance records current so managers can spot gaps"),
    (r"missing items?|wrong orders?|mix(?:ed)? up orders?|order status|order tracking",
     ("Restaurants and cafés", "Laundry and cleaning services", "Courier, freight and logistics"),
     "preserve order details and track each item through handoffs"),
    (r"expiry dates?|expired products?|expiration dates?|expir(?:e|ing) stock",
     ("Pharmacies", "Bakeries, sweets and groceries", "Agriculture and farm supplies"),
     "make approaching expiry dates visible before stock is used or sold"),
    (r"payments? (?:are )?late|late payments?|unpaid bills?|payment reminders?|cash flow",
     ("Wholesale and markets", "Schools and colleges", "Construction and building supplies"),
     "identify overdue accounts and follow up before balances accumulate"),
    (r"whatsapp messages?|messaging apps?|missed messages?|customer messages?|inquiries|enquiries",
     ("Retail and supermarkets", "Real estate and property services", "Travel agencies and tour operators"),
     "keep incoming customer messages visible until someone responds"),
    (r"repair jobs?|job cards?|spare parts?|service histories|service records?",
     ("Auto dealers and workshops", "Repair workshops and trades", "Engineering and technical services"),
     "track repair stages, parts, and promised completion dates"),
    (r"waste|overproduction|unsold products?|demand forecasts?|seasonal demand",
     ("Bakeries, sweets and groceries", "Restaurants and cafés", "Retail and supermarkets"),
     "compare demand with planned output so staff can reduce unsold stock"),
    (r"customer measurements?|fitting dates?|fitting appointments?",
     ("Clothing, textiles and footwear", "Furniture and home furnishings"),
     "keep customer specifications and fitting changes attached to the same order"),
    (r"renewal reminders?|policy expiry|policy renewals?",
     ("Insurance agencies", "Fitness, sports and recreation", "IT, software and telecommunications"),
     "flag contracts or memberships approaching renewal so staff can follow up"),
    (r"quality checks?|quality control|defect tracking|batch tracking",
     ("Factories and manufacturers", "Bakeries, sweets and groceries", "Pharmacies"),
     "record inspection results and link problems to the relevant batch"),
)


EXPLORATORY_INDUSTRIES = ("Retail and supermarkets", "Wholesale and markets", "Restaurants and cafés")


def matched_workflows(problem, solution):
    for pattern, industries, objective in WORKFLOW_INDUSTRIES:
        expression = rf"\b(?:{pattern})\b"
        if re.search(expression, problem, re.I):
            yield 6, industries, objective
        elif re.search(expression, solution, re.I):
            yield 3, industries, objective


def infer_categories(problem, solution, limit=3):
    """Prefer industries named in the brief, then infer markets from workflows."""
    explicit = set()
    for text in (problem, solution):
        explicit.update(category for category, pattern in CATEGORY_WORDS.items()
                        if re.search(rf"\b(?:{pattern})\b", text, re.I))
    weights = {}
    for weight, industries, _ in matched_workflows(problem, solution):
        for position, industry in enumerate(industries):
            weights[industry] = weights.get(industry, 0) + weight - position
    candidates = explicit or weights
    return sorted(candidates, key=lambda industry: (-weights.get(industry, 0), industry.casefold()))[:limit]


GEOCODER = "https://nominatim.openstreetmap.org/search"
MAP_ENDPOINT = "https://overpass.private.coffee/api/interpreter"
CITY_LOOKUP = "https://geocoding-api.open-meteo.com/v1/search"
PAKISTAN_AREAS = {
    "multan": (16117504, "Multan City Tehsil, Pakistan"),
    "lahore": (16117507, "Lahore City Tehsil, Pakistan"),
    "islamabad": (358002, "Islamabad Capital Territory, Pakistan"),
}
HEADERS = {"User-Agent": "MarketResearchAgent/1.0 (+https://github.com/Sania1125/customer-discovery-agent)"}
_geocode_lock = threading.Lock()


def get_json(url, params, timeout):
    try:
        response = requests.get(url, params=params, headers=HEADERS, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError):
        raise ProviderError("The public map service could not respond. Try again shortly.") from None


def place_key(name):
    return " ".join(name.casefold().split())


def nearby_window(latitude, longitude, name, country):
    lat, lon = float(latitude), float(longitude)
    if not (-89 < lat < 89 and -179.9 < lon < 179.9):
        raise ValueError("Invalid city coordinates")
    box = tuple(round(value, 5) for value in (lat - .08, lon - .08, lat + .08, lon + .08))
    return box, f"Near {name}, {country} (city-center map window)"


def boundary(city, country):
    city_key, country_key = place_key(city), place_key(country)
    if country_key in {"pakistan", "pk"} and city_key in PAKISTAN_AREAS:
        return PAKISTAN_AREAS[city_key]

    try:
        with _geocode_lock:
            try:
                results = get_json(GEOCODER, {
                    "city": city, "country": country, "format": "jsonv2", "limit": 12,
                    "addressdetails": 1, "accept-language": "en",
                }, timeout=(4, 9))
            finally:
                time.sleep(1)
    except ProviderError:
        results = []

    for item in results if isinstance(results, list) else []:
        address = item.get("address") or {}
        name = item.get("name", "")
        if country_key not in {place_key(address.get("country", "")), place_key(address.get("country_code", ""))}:
            continue
        if (place_key(name) in {city_key, f"{city_key} city", f"{city_key} municipality"}
                and item.get("osm_type") == "relation" and item.get("category") == "boundary"
                and item.get("type") == "administrative" and isinstance(item.get("osm_id"), int)
                and item.get("addresstype") not in {"state", "province", "country", "region"}):
            return item["osm_id"], item.get("display_name") or f"{name}, {country}"
        if place_key(name) == city_key and item.get("addresstype") in {"city", "town", "municipality", "village"}:
            try:
                return nearby_window(item["lat"], item["lon"], name, address["country"])
            except (KeyError, TypeError, ValueError):
                continue

    try:
        body = get_json(CITY_LOOKUP, {"name": city, "count": 30, "language": "en"}, timeout=(4, 9))
    except ProviderError:
        raise ProviderError("The city lookup services are unavailable. Try again shortly.") from None
    for item in body.get("results", []) if isinstance(body, dict) else []:
        if (place_key(item.get("name", "")) == city_key
                and country_key in {place_key(item.get("country", "")), place_key(item.get("country_code", ""))}
                and item.get("feature_code", "").startswith("PPL")):
            try:
                return nearby_window(item["latitude"], item["longitude"], item["name"], item["country"])
            except (KeyError, TypeError, ValueError):
                continue
    raise ProviderError("No matching city was found in that country. Use the city name and country name or two-letter country code.")


def query_map(area, category):
    if isinstance(area, int):
        prefix = f"area({3600000000 + area})->.place;"
        scope = "(area.place)"
    else:
        prefix = ""
        scope = "(" + ",".join(map(str, area)) + ")"
    clauses = "".join(f'nwr{scope}{filters}["name"];' for filters in overpass_filters(category))
    query = f"[out:json][timeout:18];{prefix}({clauses});out tags 130;"
    try:
        body = get_json(MAP_ENDPOINT, {"data": query}, timeout=(5, 23))
        if isinstance(body, dict) and isinstance(body.get("elements"), list) and not body.get("remark"):
            return body["elements"]
    except ProviderError:
        pass
    raise ProviderError("The map provider could not complete this city and industry search. Try again shortly.")


def map_leads(request, category, relation_id, area_label, records, retrieved_at=None):
    now = retrieved_at or datetime.now(timezone.utc)
    leads = []
    seen = set()
    for element in sorted(records, key=lambda item: (
        str(item.get("tags", {}).get("name", "")).casefold(), str(item.get("type")), str(item.get("id"))
    )):
        tags = element.get("tags") or {}
        if inactive_map_feature(tags):
            continue
        name = tags.get("name", "").strip()
        kind, element_id = element.get("type"), element.get("id")
        match = mapped_tags(tags).get(category)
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
        pieces = [f"Mapped name: {name}", excerpt, f"Search area: {area_label}"]
        claims = [
            Claim(claim=f"The map lists this named feature under {category} within the displayed search area.",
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
