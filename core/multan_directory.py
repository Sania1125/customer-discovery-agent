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


CITY_HOSTELS = {
    "multan": HOSTELS,
    "lahore": (
        ("al-makkah-girls", "Al Makkah Girls Hostel", "Old Muslim Town, Lahore",
         "https://houstel.pk/pakistan/lahore/hostels", "Al Makkah Girls Hostel\n\nGirls hostel · Old Muslim Town, Lahore"),
        ("khan", "khan hostel", "Johar Town, Lahore",
         "https://houstel.pk/pakistan/lahore/hostels", "khan hostel\n\nBoys hostel · Johar Town, Lahore"),
        ("makkah", "Makkah Boys Hostel", "Old Muslim Town, Lahore",
         "https://houstel.pk/pakistan/lahore/hostels", "Makkah Boys Hostel\nBoys hostel · Old Muslim Town, Lahore"),
    ),
    "islamabad": (
        ("royal", "Royal Inn Boys Hostel", "F-8/3, Islamabad",
         "https://houstel.pk/pakistan/islamabad/hostels", "Royal Inn Boys Hostel\nBoys hostel · F-8/3, Islamabad"),
        ("jinnah", "Jinnah Girls Hostel", "H-13, Islamabad",
         "https://houstel.pk/pakistan/islamabad/hostels", "Jinnah Girls Hostel\n\nGirls hostel · H-13, Islamabad"),
        ("bait-ul-hareem", "BAIT UL HAREEM", "G-9, Islamabad",
         "https://houstel.pk/pakistan/islamabad/hostels", "BAIT UL HAREEM\n\nGirls hostel · G-9, Islamabad"),
    ),
}


def directory_hostels(request, category):
    city = request.city.casefold()
    if request.country.casefold() not in {"pakistan", "pk"} or category != "Hostels":
        return []
    leads = []
    for slug, name, location, url, excerpt in CITY_HOSTELS.get(city, ()):
        reviewed = REVIEWED if city == "multan" else datetime(2026, 12, 11, tzinfo=timezone.utc)
        source = Source(url=url, title=name, snippet=excerpt, retrieved_at=reviewed, source_type="directory")
        claims = [
            Claim(claim=message, supporting_source_url=url, quote_or_snippet=excerpt,
                  evidence_type=kind, confidence=1)
            for kind, message in (
                ("existence", "A public directory lists this hostel at the stated location."),
                ("fit_signal", "The directory categorizes this listing as a hostel."),
            )
        ]
        leads.append(Lead(
            id=f"directory-{city}-hostels-{slug}", name=name, location=location, industry=category,
            sources=[source], claims=claims, scores=score(claims, [source]),
            explanation=build_explanation(request, claims, ExplanationChoice(roles="owner", question="workflow")),
        ))
    return rank(leads)[:request.limit]
