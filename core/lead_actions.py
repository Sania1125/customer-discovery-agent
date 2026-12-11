"""Build user-initiated search and contact links from public lead data."""
import re
from urllib.parse import urlencode

EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE = re.compile(r"(?<!\w)\+?\d[\d ()-]{6,21}\d(?!\w)")


def search_url(lead, suffix=""):
    name = lead.name.replace('"', "'")
    location = lead.location.removeprefix("Near ").split(" (", 1)[0]
    return "https://www.google.com/search?" + urlencode({"q": f'"{name}" {location} {suffix}'.strip()})


def contact_action(lead):
    """Use a cited business channel if present, otherwise offer public search."""
    for claim in lead.claims:
        if claim.evidence_type != "contact_channel" or lead.sample:
            continue
        if claim.contact_kind == "email":
            addresses = EMAIL.findall(claim.quote_or_snippet)
            if len(addresses) == 1:
                return "Email business", f"mailto:{addresses[0]}"
        if claim.contact_kind in {"phone", "whatsapp"}:
            numbers = PHONE.findall(claim.quote_or_snippet)
            if len(numbers) == 1:
                raw = numbers[0]
                digits = re.sub(r"\D", "", raw)
                if 8 <= len(digits) <= 15:
                    if claim.contact_kind == "phone":
                        number = "+" + digits if raw.startswith("+") else digits
                        return "Call business", f"tel:{number}"
                    if raw.startswith("+"):
                        return "Open WhatsApp", f"https://wa.me/{digits}"
        if claim.contact_kind in {"form", "social"}:
            return "Open contact page", claim.supporting_source_url
    return "Find contact", search_url(lead, "official website contact phone")
