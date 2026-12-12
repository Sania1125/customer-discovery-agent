"""Accessible presentation of existing scores, records, and states."""
from collections import Counter
from html import escape
from sqlite3 import Error as SQLiteError
from urllib.parse import urlencode

import streamlit as st

from core.lead_actions import contact_action, search_url
from ui.animations import celebrate_save


def score_rings(scores):
    rings = []
    for label, value, color in (
        ("Problem evidence", scores.problem, "blue"),
        ("Solution fit", scores.fit, "violet"),
        ("Reachability", scores.reachability, "teal"),
    ):
        number = int(value)
        rings.append(
            f'<div class="mr-score mr-{color}" aria-label="{label}, {number} out of 100">'
            '<svg viewBox="0 0 44 44" aria-hidden="true">'
            '<circle class="mr-ring-track" cx="22" cy="22" r="18"/>'
            f'<circle class="mr-ring-value" cx="22" cy="22" r="18" pathLength="100" style="--score:{number}"/>'
            f'</svg><strong>{number}</strong><span>{label}</span></div>'
        )
    st.markdown('<div class="mr-scores">' + "".join(rings) + "</div>", unsafe_allow_html=True)


def priority_badge():
    st.markdown('<span class="mr-priority">Top-ranked prospect</span>', unsafe_allow_html=True)


def sample_banner():
    with st.container(key="sample_notice"):
        st.warning("SAMPLE MODE · Fictional SocietyFix Hostel demo. The sample shortlist always contains three records and cannot be saved.")


def state_message(message, kind="info"):
    with st.container(key=None):
        st.markdown(
            '<svg class="mr-state-icon" viewBox="0 0 40 40" aria-hidden="true">'
            '<circle cx="17" cy="17" r="11" fill="none" stroke="currentColor" stroke-width="2"/>'
            '<path d="m25 25 9 9M12 17h10" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'
            '</svg>', unsafe_allow_html=True,
        )
        (st.error if kind == "error" else st.info)(message)


def status_pipeline(entries, stages):
    counts = Counter(entry.status for entry in entries)
    steps = []
    for index, stage in enumerate(stages):
        count = counts[stage]
        steps.append(f'<li style="--delay:{index * 60}ms"><strong>{count}</strong>'
                     f'<span>{escape(stage)}</span></li>')
    st.markdown('<ol class="mr-pipeline" aria-label="Saved leads by status">' + "".join(steps) + "</ol>",
                unsafe_allow_html=True)


def _show_evidence(lead, index, run_id):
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
        _show_evidence(lead, index, run_id)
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


def provider_chips(serper_key, openai_key):
    chips = []
    for name, configured in (("Serper", serper_key), ("OpenAI", openai_key)):
        state = "ready" if configured else "missing"
        label = "Key configured" if configured else "Key missing"
        chips.append(f'<span class="mr-provider mr-{state}"><strong>{name}</strong> {label}</span>')
    st.markdown('<div class="mr-providers">' + "".join(chips) + "</div>", unsafe_allow_html=True)
