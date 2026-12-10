"""Deterministic ranking from validated evidence."""
from collections import defaultdict
from urllib.parse import urlsplit

from schemas import Scores

RELIABILITY = {"official": 1.0, "review": .8, "directory": .65, "other": .5, "sample": 1.0}
CONTACT_POINTS = {"form": 45, "email": 40, "phone": 35, "whatsapp": 35, "social": 20}
SOURCE_POINTS = (65, 25, 10)


def source_weight(source):
    if source.published_at is None:
        recency = .7
    else:
        age = (source.retrieved_at.date() - source.published_at).days
        recency = 1 if 0 <= age <= 365 else .8 if 365 < age <= 730 else .6 if age > 730 else .7
    return RELIABILITY[source.source_type] * recency


def score(claims, sources):
    by_url = {}
    for source in sources:
        by_url[source.url] = max(by_url.get(source.url, 0), source_weight(source))
    signals = defaultdict(dict)
    channels = set()
    for claim in claims:
        url = claim.supporting_source_url
        if url not in by_url:
            continue
        if claim.evidence_type == "contact_channel" and claim.contact_kind in CONTACT_POINTS:
            channels.add(claim.contact_kind)
        host = urlsplit(url).hostname.removeprefix("www.")
        weights = signals[claim.evidence_type]
        weights[host] = max(weights.get(host, 0), by_url[url])

    problem, fit = [
        round(sum(points * weight for points, weight in zip(
            SOURCE_POINTS, sorted(signals[kind].values(), reverse=True)
        ))) for kind in ("problem_signal", "fit_signal")
    ]
    reachability = min(100, sum(CONTACT_POINTS[channel] for channel in channels))
    priority = round(.50 * problem + .35 * fit + .15 * reachability)
    strength = "Strong" if problem >= 65 else "Moderate" if problem >= 35 else "Weak" if problem else "Insufficient"
    return Scores(problem=problem, fit=fit, reachability=reachability, priority=priority, strength=strength)


def rank(leads):
    return sorted(leads, key=lambda lead: (
        -lead.scores.priority, -lead.scores.problem, lead.name.casefold(), lead.id
    ))
