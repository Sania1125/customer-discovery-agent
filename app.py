"""Streamlit entry point for Customer Discovery Agent."""
import hashlib
import hmac
import os
from concurrent.futures import ThreadPoolExecutor
from itertools import zip_longest
from sqlite3 import Error as SQLiteError
from pathlib import Path
from tempfile import TemporaryDirectory

import streamlit as st
from pydantic import ValidationError

from core.industry_fit import industry_fit
from core.llm_providers import ProviderError
from core.serper_discovery import discover_with_serper
from core.map_discovery import CATEGORIES, EXPLORATORY_INDUSTRIES, PAKISTAN_AREAS, boundary, infer_categories, map_leads, nearby_window, query_map
from core.multan_directory import directory_hostels
from core.pakistan_index import PAKISTAN_CITIES, city_center, index_records
from core.reviewed_evidence import add_reviewed_evidence
from core.search_providers import SerperProvider
from db import LeadStore
from sample_data import PRESET
from schemas import SearchRequest
from tracker_ui import render_tracker
from ui.animations import discovery_stage, radar
from ui.background3d import show_background
from ui.radar3d import show_radar
from ui.components import provider_chips, show_card, state_message
from ui.hero3d import search_hero
from ui.theme import load_theme


def setting(name, default=""):
    if name in os.environ:
        return os.environ[name]
    try:
        return st.secrets.get(name, default)
    except FileNotFoundError:
        return default


@st.cache_data(ttl=86400, max_entries=128, show_spinner=False)
def cached_boundary(city, country):
    return boundary(city, country)


@st.cache_data(ttl=3600, max_entries=128, show_spinner=False)
def cached_map(relation_id, category):
    return query_map(relation_id, category)


def city_prospects(request, category):
    pakistan = request.country.casefold() in {"pakistan", "pk"}
    city = request.city.casefold()
    window = None
    if pakistan:
        center = city_center(request.city)
        if center:
            name, latitude, longitude = center
            window = nearby_window(latitude, longitude, name, "Pakistan")
    area = PAKISTAN_AREAS.get(city) if pakistan else None
    error = None
    try:
        area_id, label = area or window or cached_boundary(request.city, request.country)
        records = cached_map(area_id, category)
        leads = map_leads(request, category, area_id, label, records)
        if leads:
            return leads, []
        if pakistan and isinstance(area_id, tuple):
            window = (area_id, label)
    except ProviderError as exc:
        error = exc
    if window:
        box, label = window
        records, checked = index_records(box, category)
        leads = map_leads(request, category, box, label, records, retrieved_at=checked)
        if leads:
            status = "The live map did not respond" if error else "The live map returned no matching listings"
            return leads, [f"{status}. Showing public map listings from {checked:%d %B %Y}."]
    leads = directory_hostels(request, category)
    if leads:
        return leads, ["Showing a dated public directory shortlist. Each source shows when it was checked."]
    if error and not window:
        raise error
    return [], ["No matching listings were found in the available map data for this area and industry."]


def search_mapped_industries(request, categories):
    def prospects(category):
        try:
            leads, warnings = city_prospects(request, category)
        except ProviderError as exc:
            leads, warnings = [], [str(exc)]
        return add_reviewed_evidence(request, category, leads), warnings

    if len(categories) == 1:
        return prospects(categories[0])

    with ThreadPoolExecutor(max_workers=len(categories)) as pool:
        results = list(pool.map(prospects, categories))
    combined = {}
    for row in zip_longest(*(leads for leads, _ in results)):
        for lead in row:
            if lead is not None:
                combined.setdefault(lead.id, lead)
    warnings = list(dict.fromkeys(message for _, messages in results for message in messages))
    return list(combined.values())[:request.limit], warnings


def sample_hostel_search():
    st.header("SocietyFix Hostel demo", anchor="research-brief")
    with st.form("hostel_sample"):
        st.text_area(
            "Problem to solve",
            value="Hostel students need a simple way to report maintenance problems and see when repairs are completed.",
            disabled=True,
        )
        st.text_area(
            "Proposed digital solution",
            value="SocietyFix lets students report issues online. Hostel management assigns and fixes each issue, "
                  "then updates its status so students can follow the progress.",
            disabled=True,
        )
        st.caption("Demo locations: Multan, Lahore, and Islamabad")
        submitted = st.form_submit_button("Find prospects", type="primary")
    if submitted:
        st.session_state["hostel_sample_searched"] = True
    if not st.session_state.get("hostel_sample_searched"):
        return

    st.header("Hostel prospects by city")
    st.caption("These public directory listings are starting points for research. "
               "Confirm each hostel’s current operations and repair process directly.")
    for city in ("Multan", "Lahore", "Islamabad"):
        request = SearchRequest(**{**PRESET, "city": city}, limit=3)
        st.subheader(city)
        for lead in directory_hostels(request, "Hostels"):
            with st.container(border=True):
                st.markdown(f"**{lead.name}**")
                st.caption(lead.location)
                st.link_button("View public directory listing", lead.sources[0].url)


def search_page(mode, store, serper_key):
    search_hero(st.session_state.get("reduced_motion", False))
    if mode == "Sample":
        sample_hostel_search()
        return
    st.header("Research brief")
    with st.form("search"):
        problem_col, solution_col = st.columns(2)
        with problem_col:
            problem = st.text_area("Problem to solve", key="problem", max_chars=2000, height=116,
                                   placeholder="Describe the business problem")
        with solution_col:
            solution = st.text_area("Proposed digital solution and main features", key="solution",
                                    max_chars=2000, height=116, placeholder="Describe what your solution does")
        city_col, country_col = st.columns(2)
        with city_col:
            city = st.selectbox("City", PAKISTAN_CITIES, index=None, key="city_picker",
                                placeholder="Select or type a city", accept_new_options=True)
        with country_col:
            country = st.text_input("Country", value="Pakistan", key="country", max_chars=100)
        data = {"problem": problem, "solution": solution, "city": city or "", "country": country}
        if mode == "Map Search":
            category = st.selectbox(
                "Mapped industry", ("Auto-detect from brief", *CATEGORIES),
                help="Type to filter industries. Choose Other mapped businesses for specialty shops, offices, and trades.",
            )
        else:
            industry = st.selectbox(
                "Target industry (optional)", ("Auto-detect from brief", *CATEGORIES),
                key="live_industry_picker", accept_new_options=True,
                help="Choose an industry, type a custom one, or let the app infer it from your brief.",
            )
            data["industry"] = "" if industry == "Auto-detect from brief" else industry or ""
        limit = st.slider("Number of leads", 3, 20, 5)
        language = st.selectbox("Outreach language", ("English", "Roman Urdu"))
        submitted = st.form_submit_button("Find prospects", type="primary")
    if submitted:
        st.session_state.pop("discovery", None)
        market_notes = {}
        try:
            request = SearchRequest(**data, limit=limit, language=language)
        except ValidationError as exc:
            labels = ", ".join(str(item["loc"][0]).replace("_", " ") for item in exc.errors())
            st.error(f"Fill in the required fields with more detail. Check {labels}.")
            return
        if mode == "Map Search":
            automatic = category == "Auto-detect from brief"
            categories = infer_categories(request.problem, request.solution) if automatic else [category]
            exploratory = not categories
            if exploratory:
                categories = EXPLORATORY_INDUSTRIES
            with st.status("Searching mapped listings…", expanded=True) as status:
                loading = st.empty()
                with loading.container():
                    show_radar()
                    radar()
                st.text("Searching selected industries and checking city coverage")
                leads, warnings = search_mapped_industries(request, categories)
                loading.empty()
                status.update(label="Map search complete", state="complete", expanded=False)
            st.session_state["market_hypotheses"] = categories if automatic else []
            st.session_state["market_exploratory"] = exploratory
            market_notes = {industry: industry_fit(request, industry, exploratory) for industry in categories}
        else:
            if not serper_key:
                state_message("Live search requires SERPER_API_KEY. Enter your key in the sidebar or ask the app owner to configure it.", "error")
                return
            with st.status("Discovering prospects…", expanded=True) as status:
                loading = st.empty()
                with loading.container():
                    show_radar()
                    radar()
                def show_stage(message):
                    st.text(discovery_stage(message))

                try:
                    leads, warnings = discover_with_serper(request, SerperProvider(serper_key), show_stage)
                except ProviderError as exc:
                    status.update(label="Discovery could not finish", state="error")
                    loading.empty()
                    state_message(str(exc), "error")
                    return
                loading.empty()
                completion = "Discovery and scoring complete" if leads else "Discovery complete"
                status.update(label=completion, state="complete", expanded=False)
            market_notes = {industry: industry_fit(request, industry)
                            for industry in dict.fromkeys(lead.industry for lead in leads)}
        st.session_state["industry_fit_notes"] = market_notes
        st.session_state["run_id"] = st.session_state.get("run_id", 0) + 1
        st.session_state["discovery"] = (mode, leads, warnings)

    stored = st.session_state.get("discovery")
    if stored and stored[0] == mode:
        _, leads, warnings = stored
        markets = st.session_state.get("market_hypotheses", []) if mode == "Map Search" else []
        if markets:
            label = "Industries to explore" if st.session_state.get("market_exploratory") else "Possible industries"
            st.caption(f"{label} · " + " · ".join(markets))
        for warning in warnings:
            if warning != "Weak source coverage. Retrieved results verified prospects but showed insufficient evidence of the problem.":
                st.info(warning)
        notes = st.session_state.get("industry_fit_notes", {})
        if not leads and not notes:
            state_message("No relevant organizations could be verified. Try broadening the industry or describing the problem in simpler terms.")
        else:
            detailed = st.sidebar.toggle("Show business sources and save controls", key="lead_details")
            if detailed:
                st.subheader(f"{len(leads)} ranked prospects")
            if detailed:
                if st.checkbox("Show only prospects with a listed business contact"):
                    leads = [lead for lead in leads
                             if any(claim.evidence_type == "contact_channel" for claim in lead.claims)]
                if not leads:
                    state_message("No prospects from this search match the selected filters.")
            for industry in notes or {None: ""}:
                if industry:
                    st.subheader(industry)
                    st.write(notes[industry])
                matches = [(index, lead) for index, lead in enumerate(leads)
                           if industry is None or lead.industry == industry]
                if industry and not matches:
                    state_message("No matching businesses shown for this industry.")
                for index, lead in matches:
                    show_card(lead, index, store, st.session_state["run_id"], detailed)


def team_access():
    passphrase = str(setting("DISCOVERY_ACCESS_TOKEN"))
    if len(passphrase) < 32:
        st.info("Live search and Saved Leads are unavailable until the app owner configures team access.")
        return False
    digest = hashlib.sha256(passphrase.encode()).digest()
    if hmac.compare_digest(st.session_state.get("team_access", b""), digest):
        if st.sidebar.button("Sign out"):
            st.session_state.pop("team_access", None)
            st.session_state.pop("discovery", None)
            st.rerun()
        return True
    with st.form("team_access_form", clear_on_submit=True):
        entered = st.text_input("Team access passphrase", type="password", max_chars=512)
        if st.form_submit_button("Unlock live access"):
            if hmac.compare_digest(hashlib.sha256(entered.encode()).digest(), digest):
                st.session_state["team_access"] = digest
                st.rerun()
            st.error("That passphrase was not accepted.")
    return False


def personal_live_credentials():
    """Collect keys from a public visitor without touching owner configuration."""
    st.info("Live search uses Serper to find current web listings. It uses your Serper query allowance.")
    st.caption("Your key stays in this session. Export saved leads before closing the app.")

    def clear_key():
        st.session_state.pop("personal_serper_key", None)

    with st.sidebar.expander("Personal Live API key", expanded=True):
        serper = st.text_input("Serper API key", type="password", key="personal_serper_key", max_chars=512)
        st.button("Clear session key", on_click=clear_key)
    return serper.strip()


def session_tracker(key):
    if key not in st.session_state:
        st.session_state[key] = TemporaryDirectory(prefix="discovery-session-")
    return LeadStore(Path(st.session_state[key].name) / "leads.sqlite3")


def main():
    st.set_page_config(page_title="Customer Discovery Agent · Finding Real Buyers for Digital Solutions",
                       page_icon="🔎", layout="wide")
    load_theme(st.session_state.get("reduced_motion", False))
    show_background()
    serper_key = setting("SERPER_API_KEY")
    with st.sidebar:
        st.markdown('<span style="color:var(--blue)" aria-hidden="true">◇</span> **Customer Discovery Agent**',
                    unsafe_allow_html=True)
        st.header("Discovery settings")
        st.toggle("Light appearance", key="market_light")
        st.toggle("Reduce motion", key="reduced_motion",
                  help="Stop the globe animation and decorative motion. System reduced-motion preferences also apply.")
        st.caption("Listings marked closed or inactive are excluded. Use Search live to check whether a business is still operating.")
        mode = st.radio("Mode", ("Map Search", "Sample", "Live"))
        page = st.radio("Go to", ("Search", "Saved Leads"))
        provider_status = st.empty()
        with st.expander("Providers and scoring"):
            st.write("Problem evidence and solution fit score their own signal type. Use the best source per hostname "
                     "after removing www. The top three get 65, 25 and 10 points before weighting.")
            st.write("Reliability · official 1.0, review 0.8, directory 0.65, other 0.5, sample 1.0. "
                     "Recency · within 365 days 1.0, within 730 days 0.8, older 0.6, unknown 0.7.")
            st.write("Reachability · form 45, email 40, phone 35, WhatsApp 35, social 20. Count each category once and cap at 100.")
            st.write("Priority · 50% problem evidence + 35% fit + 15% reachability. "
                     "Ties use higher problem score, then alphabetical name, then lead ID. "
                     "Evidence badges use the problem score: strong ≥65, moderate ≥35, weak >0, insufficient 0.")
    if mode == "Map Search":
        with st.sidebar:
            st.caption("Map data © OpenStreetMap contributors · [License](https://www.openstreetmap.org/copyright).")
            st.caption("Saved map leads stay in this browser session. Export a CSV backup before closing it.")
    personal_live = mode == "Live" and len(str(setting("DISCOVERY_ACCESS_TOKEN"))) < 32
    if mode == "Live":
        scope = "personal" if personal_live else "team"
        if st.session_state.get("live_scope") != scope:
            stored = st.session_state.get("discovery")
            if stored and stored[0] == "Live":
                st.session_state.pop("discovery")
            st.session_state["live_scope"] = scope
    if personal_live:
        serper_key = personal_live_credentials()
    with provider_status.container():
        provider_chips(serper_key)
    if mode == "Live" and not personal_live and not team_access():
        return
    path = Path(setting("DISCOVERY_DB_PATH", "discovery.sqlite3")).expanduser()
    try:
        store = None
        if mode == "Map Search":
            store = session_tracker("map_tracker_dir")
        elif personal_live:
            store = session_tracker("personal_live_tracker_dir")
        elif mode == "Live":
            store = LeadStore(path)
        if page == "Saved Leads":
            if mode == "Sample":
                st.info("Switch to Live mode to open your saved prospects.")
            else:
                render_tracker(store)
        else:
            search_page(mode, store, serper_key)
    except (SQLiteError, OSError):
        st.error("The tracker database could not be opened. Check its configured path and write permissions.")


if __name__ == "__main__":
    main()
