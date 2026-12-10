"""Official Serper API access. No direct page requests are made."""

from datetime import date, datetime, timezone
from typing import Protocol
from urllib.parse import urlsplit
import re

import requests

from schemas import Source
from core.llm_providers import ProviderError, checked
from core.safety import public_url, suspicious


class SearchProvider(Protocol):
    def search(self, query: str) -> list[Source]: ...


DIRECTORIES = {"google.com", "tripadvisor.com", "booking.com", "hostelworld.com", "yelp.com", "pakbiz.com", "bizsouthasia.com", "pk.worldorgs.com", "cybo.com", "zameen.com", "businesslist.pk"}
SOCIAL = {"facebook.com", "instagram.com", "linkedin.com"}


def domain(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host.removeprefix("www.")


def on_domain(host: str, domains: set[str]) -> bool:
    return any(host == item or host.endswith("." + item) for item in domains)


def classify_url(url: str, title: str) -> str:
    host = domain(url)
    if (
        re.search(r"\breviews?\b", title, re.I)
        and on_domain(host, DIRECTORIES)
    ) or on_domain(host, {"trustpilot.com"}):
        return "review"
    if on_domain(host, DIRECTORIES):
        return "directory"
    return "other"


def parse_date(raw: object) -> date | None:
    if not isinstance(raw, str):
        return None
    for date_format in ("%Y-%m-%d", "%b %d, %Y", "%d %b %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(raw, date_format).date()
        except ValueError:
            continue
    return None


class SerperProvider:
    url = "https://google.serper.dev/search"

    def __init__(self, key: str):
        self.key = key

    def search(self, query: str) -> list[Source]:
        if not self.key:
            raise ProviderError("Serper is missing SERPER_API_KEY. Configure it or switch to Sample mode.")
        try:
            response = requests.post(
                self.url,
                headers={"X-API-KEY": self.key},
                json={"q": query, "num": 10, "hl": "en"},
                timeout=(5, 15),
                allow_redirects=False,
            )
        except requests.RequestException:
            raise ProviderError("Serper could not be reached. Check the connection and retry.") from None
        checked(response, "Serper")
        try:
            body = response.json()
            organic = body.get("organic", [])
            if not isinstance(organic, list):
                raise TypeError
        except (ValueError, AttributeError, TypeError):
            raise ProviderError("Serper returned an unreadable results page. Try the search again.") from None

        now = datetime.now(timezone.utc)
        sources = []
        for result in organic:
            if not isinstance(result, dict):
                continue
            url = result.get("link")
            title = result.get("title")
            snippet = result.get("snippet")
            if not all(isinstance(value, str) for value in (url, title, snippet)):
                continue
            if not public_url(url) or not title.strip() or suspicious(title + " " + snippet):
                continue
            sources.append(
                Source(
                    url=url,
                    title=title[:300],
                    snippet=snippet[:1200],
                    retrieved_at=now,
                    source_type=classify_url(url, title),
                    published_at=parse_date(result.get("date")),
                )
            )
        return sources
