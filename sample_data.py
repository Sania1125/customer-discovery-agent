"""Offline demo fixtures. No organization or excerpt in this module is real."""
from datetime import datetime, timezone

from core.explain import ExplanationChoice, build_explanation
from core.scoring import rank, score
from schemas import Claim, Lead, Source

PRESET = {
    "city": "Multan", "country": "Pakistan", "industry": "Hostels",
    "problem": "Hostel managers struggle to record, assign, and follow up on maintenance complaints.",
    "solution": "SocietyFix Hostel is a dashboard where students submit complaints and staff assign, track, and resolve them.",
}


def sample_leads(request):
    timestamp = datetime.now(timezone.utc)
    leads = []
    for letter, note in (
        ("A", "I reported the broken fan twice and waited a week for repair."),
        ("B", "The hostel office accepts maintenance requests at the front desk."),
        ("C", "Sample Hostel C offers student accommodation."),
    ):
        name = f"Sample Hostel {letter}"
        root = f"https://sample-hostel-{letter.lower()}.example"
        snippets = [("listing", f"{name}, Multan, Pakistan. Private student hostel.", "existence")]
        if letter != "C":
            snippets.append(("service", "Private student accommodation with an on-site hostel office.", "fit_signal"))
        if letter == "A":
            snippets.extend([
                ("review", note, "problem_signal"),
                ("contact", "Use our business enquiry form to reach the hostel office.", "contact_channel"),
            ])
        sources, claims = [], []
        for path, excerpt, kind in snippets:
            source = Source(url=f"{root}/{path}", title=f"Fictional {path}", snippet=excerpt, retrieved_at=timestamp,
                            source_type="sample", published_at=timestamp.date())
            sources.append(source)
            claims.append(Claim(claim=excerpt, quote_or_snippet=excerpt, supporting_source_url=source.url,
                                evidence_type=kind, confidence=1, contact_kind="form" if path == "contact" else None))
        leads.append(Lead(id=f"sample-{letter}", name=name, location="Multan, Pakistan", industry="Hostels",
                          sources=sources, claims=claims, sample=True, scores=score(claims, sources),
                          explanation=build_explanation(request, claims, ExplanationChoice(roles="admin", question="follow_up"))))
    return rank(leads)
