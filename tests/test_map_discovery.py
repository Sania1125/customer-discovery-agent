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


def test_directory_fallback_is_limited_to_multan_hostels():
    from core.multan_directory import multan_hostels

    request = SearchRequest(**PRESET)
    assert multan_hostels(request.model_copy(update={"city": "Lahore"}), "Hostels") == []
    assert multan_hostels(request, "Pharmacies") == []
    results = multan_hostels(request, "Hostels")
    assert len(results) == 5
    assert all(lead.sources and lead.scores.problem == 0 for lead in results)
