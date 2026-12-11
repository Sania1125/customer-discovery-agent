"""Recognize explicit closure markers without interpreting ordinary closing hours."""
import re

TRUE = {"yes", "true", "1"}
INACTIVE = {"vacant", "abandoned", "disused", "demolished", "removed", "permanently_closed"}
LIFECYCLES = ("disused", "abandoned", "demolished", "removed")
BUSINESS_KEYS = ("shop", "office", "craft", "company", "amenity", "tourism", "healthcare", "industrial")
CLOSED_LABEL = re.compile(r"\bpermanently[ _-]+closed\b", re.I)


def _marked_closed(text):
    match = CLOSED_LABEL.search(text)
    if not match:
        return False
    prefix = text[:match.start()].strip()
    return not re.search(r"\b(?:not|isn't|never|may be|might be)\W*$", prefix, re.I)


def inactive_map_feature(tags):
    normalized = {key: value.strip().casefold() for key, value in tags.items()}
    if _marked_closed(normalized.get("name", "")) or _marked_closed(normalized.get("name:en", "")):
        return True
    if any(normalized.get(flag) in TRUE for flag in ("permanently_closed", "closed:permanent", *LIFECYCLES)):
        return True
    if normalized.get("opening_hours") in {"closed", "off"}:
        return True
    if normalized.get("operating_status") in {"permanently_closed", "permanently closed"}:
        return True
    for key in BUSINESS_KEYS:
        current = normalized.get(key)
        if current in INACTIVE or current == "closed":
            return True
        if current and any(normalized.get(f"{prefix}:{key}") in {current, *TRUE} for prefix in LIFECYCLES):
            return True
    return False


def source_marks_closed(name, source):
    if _marked_closed(source.title):
        return True
    snippet = source.snippet.strip()
    if CLOSED_LABEL.match(snippet):
        return True
    exact_name = re.escape(name)
    return bool(re.search(
        rf"(?<!\w){exact_name}\s*(?:is\s+|has been\s+|[:–—-]\s*|\(\s*)"
        rf"permanently[ _-]+closed\b", snippet, re.I,
    ))
