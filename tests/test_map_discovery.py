from core.map_discovery import map_leads
from sample_data import PRESET
from schemas import SearchRequest


def test_map_results_cite_matching_features_without_asserting_problems():
    records = [
        {"type": "node", "id": 12, "tags": {"name": "Fixture Residence", "tourism": "hostel"}},
        {"type": "way", "id": 13, "tags": {"name": "Fixture Residence", "building": "dormitory"}},
        {"type": "node", "id": 14, "tags": {"name": "Unrelated Shop", "shop": "chemist"}},
    ]
    result = map_leads(SearchRequest(**PRESET), "Hostels", 16117504, "Multan City Tehsil, Pakistan", records)
    assert len(result) == 1
    lead = result[0]
    assert not lead.sample
    assert lead.sources[0].url == "https://www.openstreetmap.org/node/12"
    assert lead.scores.problem == 0 and lead.scores.fit > 0
    assert "Insufficient evidence" in lead.explanation.why


def test_directory_fallback_is_limited_to_directory_hostels():
    from core.multan_directory import directory_hostels

    request = SearchRequest(**PRESET)
    assert len(directory_hostels(request.model_copy(update={"city": "Lahore"}), "Hostels")) == 3
    assert directory_hostels(request.model_copy(update={"city": "Paris"}), "Hostels") == []
    assert directory_hostels(request, "Pharmacies") == []
    results = directory_hostels(request, "Hostels")
    assert len(results) == 5
    assert all(lead.sources and lead.scores.problem == 0 for lead in results)



def test_city_lookup_accepts_city_points_and_checks_country(monkeypatch):
    from core import map_discovery

    monkeypatch.setattr(map_discovery.time, "sleep", lambda _: None)
    monkeypatch.setattr(map_discovery, "get_json", lambda url, params, timeout: [
        {"name": "Hyderabad", "addresstype": "city", "lat": "17", "lon": "78",
         "address": {"country": "India", "country_code": "in"}},
        {"name": "Hyderabad", "addresstype": "city", "lat": "25.38", "lon": "68.37",
         "address": {"country": "Pakistan", "country_code": "pk"}},
    ])
    area, label = map_discovery.boundary("Hyderabad", "Pakistan")
    assert area == (25.3, 68.29, 25.46, 68.45)
    assert label.startswith("Near Hyderabad, Pakistan")


def test_known_cities_do_not_need_external_geocoder():
    from core.map_discovery import boundary

    assert boundary("Lahore", "Pakistan")[0] == 16117507
    assert boundary("Islamabad", "PK")[0] == 358002



def test_map_industry_infers_the_changed_brief():
    from core.map_discovery import infer_categories

    assert infer_categories("Pharmacies run out of stock.", "Inventory dashboard") == ["Pharmacies"]
    assert infer_categories("Customers wait too long.", "Restaurant queue dashboard") == ["Restaurants and cafés"]
    assert infer_categories("We want an online dashboard.", "Operations app") == []


def test_pakistan_map_index_supplies_real_figures_when_provider_is_down(monkeypatch):
    import app
    from core.llm_providers import ProviderError

    def unavailable(*args):
        raise ProviderError("Unavailable")

    monkeypatch.setattr(app, "cached_map", unavailable)
    for city in ("Karachi", "Quetta", "Peshawar", "Faisalabad"):
        request = SearchRequest(**(PRESET | {"city": city, "industry": "Pharmacies"}))
        leads, messages = app.city_prospects(request, "Pharmacies")
        assert leads and "public map listings from" in messages[0]
        assert all(city in lead.location and lead.sources[0].url.startswith("https://www.openstreetmap.org/")
                   for lead in leads)


def test_reviewed_signal_matches_city_and_maintenance_problem():
    from core.reviewed_evidence import AMNA_REVIEW, add_reviewed_evidence

    request = SearchRequest(**PRESET)
    lead, = add_reviewed_evidence(request, "Hostels", [])
    signal, = [claim for claim in lead.claims if claim.evidence_type == "problem_signal"]
    assert lead.scores.problem > 0 and signal.supporting_source_url == AMNA_REVIEW
    assert "current status" in signal.claim
    assert add_reviewed_evidence(request.model_copy(update={"city": "Karachi"}), "Hostels", []) == []
    assert add_reviewed_evidence(request.model_copy(update={"problem": "Hostel billing takes too long."}), "Hostels", []) == []


def test_expanded_industries_and_other_businesses_are_classified():
    from core.industries import CATEGORIES, OTHER, mapped_tags, overpass_filters
    from core.map_discovery import infer_categories

    assert len(CATEGORIES) == 37
    assert mapped_tags({"shop": "car_repair"}) == {"Auto dealers and workshops": ("shop", "car_repair")}
    assert mapped_tags({"man_made": "works"}) == {"Factories and manufacturers": ("man_made", "works")}
    assert mapped_tags({"office": "it"}) == {"IT, software and telecommunications": ("office", "it")}
    assert mapped_tags({"shop": "musical_instrument"}) == {OTHER: ("shop", "musical_instrument")}
    assert mapped_tags({"shop": "vacant"}) == {}
    assert any("vacant" in clause and "chemist" in clause for clause in overpass_filters(OTHER))
    assert infer_categories("Local bakeries need inventory alerts.", "") == ["Bakeries, sweets and groceries"]


def test_public_contact_actions_never_require_an_invented_number():
    from urllib.parse import parse_qs, urlsplit
    from core.lead_actions import contact_action, search_url

    request = SearchRequest(**PRESET)
    items = [{"type": "node", "id": 12, "tags": {
        "name": "Fixture Residence", "tourism": "hostel", "contact:phone": "+92 61 1234567",
    }}]
    lead, = map_leads(request, "Hostels", 16117504, "Near Multan, Pakistan (city-center map window)", items)
    assert contact_action(lead) == ("Call business", "tel:+92611234567")
    query, = parse_qs(urlsplit(search_url(lead)).query)["q"]
    assert query == '"Fixture Residence" Multan, Pakistan'

    items[0]["tags"].pop("contact:phone")
    no_phone, = map_leads(request, "Hostels", 16117504, "Multan, Pakistan", items)
    label, url = contact_action(no_phone)
    assert label == "Find contact"
    assert "official website contact phone" in parse_qs(urlsplit(url).query)["q"][0]


def test_map_search_omits_closed_and_retains_regular_closing_hours():
    request = SearchRequest(**PRESET)
    fixtures = [
        {"name": "Active Residence", "tourism": "hostel", "opening_hours": "Mo-Fr 08:00-18:00; Su off"},
        {"name": "Former Residence", "tourism": "hostel", "disused:tourism": "hostel"},
        {"name": "Closed Residence (Permanently closed)", "tourism": "hostel"},
        {"name": "Closed Residency", "tourism": "hostel", "opening_hours": "closed"},
        {"name": "Old Location", "tourism": "hostel", "permanently_closed": "yes"},
    ]
    records = [{"type": "node", "id": idx, "tags": tags} for idx, tags in enumerate(fixtures, 1)]
    assert [lead.name for lead in map_leads(request, "Hostels", 16117504, "Multan", records)] == ["Active Residence"]


def test_named_public_closure_does_not_treat_temporary_closure_as_permanent():
    from types import SimpleNamespace
    from core.operating_status import source_marks_closed

    assert source_marks_closed("Central Shop", SimpleNamespace(title="Central Shop", snippet="Central Shop is permanently closed."))
    assert not source_marks_closed("Central Shop", SimpleNamespace(title="Central Shop", snippet="Central Shop is temporarily closed."))
    assert not source_marks_closed("Central Shop", SimpleNamespace(title="Central Shop", snippet="A nearby store is permanently closed."))



def test_auto_detect_finds_multiple_markets_from_workflow_without_industry_names():
    from core.map_discovery import infer_categories

    assert infer_categories("Stockouts result in lost sales.", "Reorder alerts") == [
        "Retail and supermarkets", "Pharmacies", "Wholesale and markets",
    ]
    assert infer_categories("Customers miss appointments.", "Automated reminders") == [
        "Clinics and hospitals", "Beauty salons and barbers", "Dentists, laboratories and optical care",
    ]
    assert infer_categories("Pharmacies and supermarkets face stockouts.", "Stock dashboard") == [
        "Retail and supermarkets", "Pharmacies",
    ]


def test_multi_industry_search_shares_the_result_limit_across_markets(monkeypatch):
    import app
    from core.llm_providers import ProviderError
    from core.map_discovery import infer_categories

    def unavailable(*args):
        raise ProviderError("Unavailable")

    monkeypatch.setattr(app, "cached_map", unavailable)
    request = SearchRequest(city="Karachi", country="Pakistan", problem="Stockouts cause lost sales.",
                            solution="Inventory alerts and reorder suggestions.", limit=3)
    markets = infer_categories(request.problem, request.solution)
    leads, warnings = app.search_mapped_industries(request, markets)
    assert [lead.industry for lead in leads] == markets
    assert len({lead.id for lead in leads}) == 3
    assert len(warnings) == 1


def test_industry_fit_explains_where_to_validate_and_what_to_test():
    from core.industry_fit import industry_fit

    request = SearchRequest(city="Karachi", country="Pakistan", problem="Stockouts cause lost sales.",
                            solution="Inventory alerts and reorder suggestions.")
    pharmacy = industry_fit(request, "Pharmacies")
    retail = industry_fit(request, "Retail and supermarkets")
    assert "medicine stock checks and supplier orders" in pharmacy
    assert "shelf restocking and checkout operations" in retail
    assert "could identify stock that is running low" in pharmacy
    assert "Ask whether" in industry_fit(request, "Pharmacies", exploratory=True)
