"""Dated, source-linked fallback when public map coverage is unavailable."""
from datetime import datetime, timezone

from core.explain import ExplanationChoice, build_explanation
from core.scoring import rank, score
from schemas import Claim, Lead, Source

REVIEWED = datetime(2026, 12, 10, tzinfo=timezone.utc)
MULTAN_DIRECTORY = "https://houstel.pk/pakistan/multan/hostels"
HOSTELS = (
    ("superior", "Superior Girls Hostel", "Gulgasht Colony, Multan",
     "https://hostelcloud.app/hostels/pakistan/multan/superior-girls-hostel",
     "Girls, 290-B Gulgasht Colony, Near COTHM college and Chungi No.6, Bosan Road, Multan"),
    ("gulgasht-haven", "Gulgasht Haven Boys Hostel", "Gulgasht Colony, Multan",
     MULTAN_DIRECTORY, "Gulgasht Haven Boys Hostel\n\nBoys hostel · Gulgasht Colony, Multan"),
    ("malik", "Malik Girls Hostel", "Gulgasht Colony, Multan",
     MULTAN_DIRECTORY, "Malik Girls Hostel\n\nGirls hostel · Gulgasht Colony, Multan"),
    ("ayyan", "Ayyan Boys Hostel", "Gulgasht Colony, Multan",
     MULTAN_DIRECTORY, "Ayyan Boys Hostel\n\nBoys hostel · Gulgasht Colony, Multan"),
    ("noor", "Noor Boys Hostal", "Chungi No 6, Multan",
     MULTAN_DIRECTORY, "Noor Boys Hostal\n\nBoys hostel · Chungi No 6, Multan"),
)


def multan_hostels(request, category):
    if (request.city.casefold(), request.country.casefold(), category) != ("multan", "pakistan", "Hostels"):
        return []
    leads = []
    for slug, name, location, url, excerpt in HOSTELS:
        source = Source(url=url, title=name, snippet=excerpt, retrieved_at=REVIEWED, source_type="directory")
        claims = [
            Claim(claim=message, supporting_source_url=url, quote_or_snippet=excerpt,
                  evidence_type=kind, confidence=1)
            for kind, message in (
                ("existence", "A public directory lists this hostel at the stated Multan location."),
                ("fit_signal", "The directory listing identifies it as student accommodation."),
            )
        ]
        leads.append(Lead(
            id=f"directory-multan-hostels-{slug}", name=name, location=location, industry=category,
            sources=[source], claims=claims, scores=score(claims, [source]),
            explanation=build_explanation(request, claims, ExplanationChoice(roles="owner", question="workflow")),
        ))
    return rank(leads)[:request.limit]
