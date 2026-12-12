"""Streamlit entry point for Market Research Agent."""
import hashlib
import hmac
import os
from concurrent.futures import ThreadPoolExecutor
from itertools import zip_longest
from sqlite3 import Error as SQLiteError
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

import streamlit as st
from pydantic import ValidationError

from core.industry_fit import industry_fit
from core.lead_actions import contact_action, search_url
from core.llm_providers import OpenAIProvider, ProviderError
from core.pipeline import discover
from core.map_discovery import CATEGORIES, EXPLORATORY_INDUSTRIES, PAKISTAN_AREAS, boundary, infer_categories, map_leads, nearby_window, query_map
from core.multan_directory import directory_hostels
from core.pakistan_index import PAKISTAN_CITIES, city_center, index_records
from core.reviewed_evidence import add_reviewed_evidence
from core.search_providers import SerperProvider
from db import LeadStore
from sample_data import PRESET, sample_leads
from schemas import SearchRequest
from tracker_ui import render_tracker
from ui.animations import celebrate_save, discovery_stage, radar
from ui.components import priority_badge, sample_banner, score_rings, state_message
from ui.hero3d import search_hero
from ui.theme import load_theme


def setting(name, default=""):
    if name in os.environ:
        return os.environ[name]
    try:
        return st.secrets.get(name, default)
    except FileNotFoundError:
        return default


def show_card(lead, index, store, run_id, detailed):
    scores = lead.scores
    with st.container(border=True, key=f"lead_card_{index}_{run_id}_{lead.id}"):
        st.subheader(escape(lead.name))
        if not lead.sample:
            if index == 0:
                priority_badge()
            search_column, contact_column = st.columns(2)
            with search_column:
                st.link_button("Search live", search_url(lead), key=f"search-{run_id}-{index}")
            with contact_column:
                label, url = contact_action(lead)
                st.link_button(label, url, key=f"contact-{run_id}-{index}")
        score_rings(scores)
        if not detailed:
            if not scores.problem:
                st.caption("Insufficient public evidence of the stated problem.")
            return
        st.caption(f"{lead.location} · {lead.industry}")
        if lead.sample:
            st.badge("SAMPLE", color="orange")
        st.badge(f"{scores.strength} evidence", color="green" if scores.problem else "gray")
        st.markdown(f"**Investigate Priority · {scores.priority}/100**")
        st.caption(f"Problem evidence {scores.problem} · Solution fit {scores.fit} · Reachability {scores.reachability}")
        signals = [claim for claim in lead.claims if claim.evidence_type == "problem_signal"]
        if signals:
            st.badge("Reported problem · follow up", color="blue")
            with st.expander("Reported problem signals", expanded=True):
                for signal_index, claim in enumerate(signals):
                    st.text(claim.claim)
                    st.text(claim.quote_or_snippet)
                    if not lead.sample:
                        st.link_button("Read the source for this report", claim.supporting_source_url,
                                       key=f"report-{run_id}-{index}-{signal_index}")
        else:
            st.badge("Public listing · research first", color="gray")
            st.caption("Sources identify the organization. No public report of the stated problem was found in these sources.")
        channel_label = "Fictional channel" if lead.sample else "Public channel"
        contacts = [claim for claim in lead.claims if claim.evidence_type == "contact_channel"]
        for claim in contacts:
            st.text(f"{channel_label} ({claim.contact_kind}) · {claim.quote_or_snippet}")
        if not contacts:
            st.caption("No public business contact channel verified in the retrieved excerpts.")
        with st.expander("Sources and what they support"):
            if not lead.sample and not signals:
                query = urlencode({"q": f'"{lead.name}" {lead.location} reviews complaints'})
                st.link_button("Search the web for public reviews", f"https://www.google.com/search?{query}",
                               key=f"review-search-{run_id}-{index}")
                st.caption("This opens a web search. Review each result before treating it as evidence.")
            for source_index, source in enumerate(lead.sources, start=1):
                if lead.sample:
                    st.text(f"SAMPLE · {source.title}")
                    st.caption("Fictional source for demonstration")
                else:
                    st.link_button(f"Open source {source_index} for lead {index + 1}", source.url)
                    st.text(source.title)
                    st.caption(f"{source.source_type.title()} · retrieved {source.retrieved_at.isoformat()}")
                st.text(source.snippet)
                for claim in lead.claims:
                    if claim.supporting_source_url == source.url:
                        st.text(f"{claim.evidence_type.replace('_', ' ').title()} · {claim.claim}")
        with st.expander("Validation and outreach"):
            st.text(f"Likely users (hypothesis) · {lead.explanation.users}")
            st.text(f"Likely approver (hypothesis) · {lead.explanation.approver}")
            st.text(lead.explanation.question)
            st.text_area("Edit outreach draft", value=lead.explanation.draft,
                         key=f"draft-{run_id}-{lead.id}", height=140)
        if st.button("Save lead", disabled=lead.sample, key=f"save-{run_id}-{lead.id}"):
            try:
                store.save(lead)
                st.success("Lead saved. Add conversation notes in Saved Leads.")
                if not st.session_state.get("reduced_motion", False):
                    celebrate_save()
            except (ValueError, OSError, SQLiteError):
                st.error("The lead could not be saved. Check that the tracker database is writable.")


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


def search_page(mode, store, serper_key, openai_key, provider, model):
    search_hero(st.session_state.get("reduced_motion", False))
    st.header("Research brief")
    with st.form("search"):
        data = PRESET if mode == "Sample" else {}
        if mode != "Sample":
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
                data["industry"] = st.text_input("Target industry (optional)", key="industry", max_chars=120)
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
        if mode == "Sample":
            leads, warnings = sample_leads(request), []
        elif mode == "Map Search":
            automatic = category == "Auto-detect from brief"
            categories = infer_categories(request.problem, request.solution) if automatic else [category]
            exploratory = not categories
            if exploratory:
                categories = EXPLORATORY_INDUSTRIES
            with st.status("Searching mapped listings…", expanded=True) as status:
                loading = st.empty()
                with loading.container():
                    radar()
                st.text("Searching selected industries and checking city coverage")
                leads, warnings = search_mapped_industries(request, categories)
                loading.empty()
                status.update(label="Map search complete", state="complete", expanded=False)
            st.session_state["market_hypotheses"] = categories if automatic else []
            st.session_state["market_exploratory"] = exploratory
            market_notes = {industry: industry_fit(request, industry, exploratory) for industry in categories}
        else:
            if provider != "openai":
                state_message("Set LLM_PROVIDER to openai to enable live discovery.", "error")
                return
            if not serper_key or not openai_key:
                state_message("Live discovery requires SERPER_API_KEY and OPENAI_API_KEY. Add them in Streamlit secrets or your environment.", "error")
                return
            with st.status("Discovering prospects…", expanded=True) as status:
                loading = st.empty()
                with loading.container():
                    radar()
                try:
                    leads, warnings = discover(
                        request, SerperProvider(serper_key), OpenAIProvider(openai_key, model),
                        lambda message: st.text(discovery_stage(message)),
                    )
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
            st.info(warning)
        notes = st.session_state.get("industry_fit_notes", {})
        if not leads and not notes:
            state_message("No relevant organizations could be verified. Try broadening the industry or describing the problem in simpler terms.")
        else:
            detailed = mode == "Sample" or st.sidebar.toggle("Show evidence and save controls", key="lead_details")
            if detailed:
                st.subheader(f"{len(leads)} ranked prospects")
            if mode != "Sample" and detailed:
                with_evidence = sum(any(claim.evidence_type == "problem_signal" for claim in lead.claims) for lead in leads)
                st.caption(f"{with_evidence} of {len(leads)} have a cited public problem signal.")
                evidence_only = st.checkbox("Show only prospects with cited problem evidence")
                contact_only = st.checkbox("Show only prospects with a listed business contact")
                leads = [
                    lead for lead in leads
                    if (not evidence_only or any(claim.evidence_type == "problem_signal" for claim in lead.claims))
                    and (not contact_only or any(claim.evidence_type == "contact_channel" for claim in lead.claims))
                ]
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


def main():
    st.set_page_config(page_title="Market Research Agent · Finding Real Buyers for Digital Solutions",
                       page_icon="🔎", layout="wide")
    load_theme(st.session_state.get("reduced_motion", False))
    serper_key = setting("SERPER_API_KEY")
    openai_key = setting("OPENAI_API_KEY")
    provider = str(setting("LLM_PROVIDER", "openai")).lower()
    model = setting("OPENAI_MODEL", "gpt-4o-mini")
    with st.sidebar:
        st.markdown('<span style="color:#79ecd4" aria-hidden="true">◇</span> **Market Research Agent**',
                    unsafe_allow_html=True)
        st.header("Discovery settings")
        st.toggle("Reduce motion", key="reduced_motion",
                  help="Stop the globe animation and decorative motion. System reduced-motion preferences also apply.")
        st.caption("Listings marked closed or inactive are excluded. Use Search live to check whether a business is still operating.")
        mode = st.radio("Mode", ("Map Search", "Sample", "Live"))
        page = st.radio("Go to", ("Search", "Saved Leads"))
        st.caption("Serper · " + ("key configured" if serper_key else "key missing"))
        st.caption("OpenAI · " + ("key configured" if openai_key else "key missing"))
        with st.expander("Scoring and ranking"):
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
    if mode == "Sample":
        sample_banner()
    if mode == "Live" and not team_access():
        return
    path = Path(setting("DISCOVERY_DB_PATH", "discovery.sqlite3")).expanduser()
    try:
        store = None
        if mode == "Map Search":
            if "map_tracker_dir" not in st.session_state:
                st.session_state["map_tracker_dir"] = TemporaryDirectory(prefix="discovery-map-")
            store = LeadStore(Path(st.session_state["map_tracker_dir"].name) / "leads.sqlite3")
        elif mode == "Live":
            store = LeadStore(path)
        if page == "Saved Leads":
            if mode == "Sample":
                st.info("Switch to Live mode to open your saved prospects.")
            else:
                render_tracker(store)
        else:
            search_page(mode, store, serper_key, openai_key, provider, model)
    except (SQLiteError, OSError):
        st.error("The tracker database could not be opened. Check its configured path and write permissions.")


if __name__ == "__main__":
    main()
