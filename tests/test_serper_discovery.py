from datetime import datetime, timezone

import pytest

from core.llm_providers import ProviderError
from core.serper_discovery import discover_with_serper
from schemas import SearchRequest, Source


def source(title, snippet, slug):
    return Source(
        title=title, snippet=snippet, url=f"https://directory.example/{slug}",
        retrieved_at=datetime.now(timezone.utc), source_type="directory",
    )


def request():
    return SearchRequest(
        problem="Pharmacies need to track stock.", solution="A dashboard with reorder alerts.",
        city="Karachi", country="Pakistan",
    )


def test_serper_filters_and_deduplicates_listings():
    accepted = source("Example Pharmacy, Karachi", "Address: Main Road, Karachi.", "pharmacy")
    outside = source("Out of Town Pharmacy", "Serves Karachi. Address: Main Road, Lahore.", "outside")
    roundup = source("Top 10 pharmacies in Karachi", "List of pharmacies in Karachi.", "roundup")
    closed = source("Closed Pharmacy, Karachi", "Closed Pharmacy is permanently closed.", "closed")
    queries = []

    class Search:
        def search(self, query):
            queries.append(query)
            return [accepted, outside, roundup, closed]

    leads, warnings = discover_with_serper(request(), Search())
    assert len(queries) == 2
    assert not warnings
    assert [lead.name for lead in leads] == ["Example Pharmacy"]
    assert leads[0].claims[0].supporting_source_url == accepted.url
    assert {claim.evidence_type for claim in leads[0].claims} == {"existence"}


def test_serper_outage_surfaces_provider_error():
    class Offline:
        def search(self, query):
            raise ProviderError("Serper could not be reached.")

    with pytest.raises(ProviderError, match="Serper could not be reached"):
        discover_with_serper(request(), Offline())
