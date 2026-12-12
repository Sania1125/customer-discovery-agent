"""Render the saved-lead tracker on the Streamlit navigation."""

from __future__ import annotations

import sqlite3

import pandas as pd
import streamlit as st

from db import MAX_NOTES, STATUSES, LeadStore, SavedLead
from ui.components import state_message, status_pipeline
from ui.funnel3d import show_funnel


def _matches(entries: list[SavedLead]) -> list[SavedLead]:
    if not entries:
        return []
    fields = pd.DataFrame(
        {
            "Industry": [entry.lead.industry for entry in entries],
            "Status": [entry.status for entry in entries],
            "Evidence strength": [entry.lead.scores.strength for entry in entries],
        }
    )
    keep = pd.Series(True, index=fields.index)
    for label in fields.columns:
        options = sorted(fields[label].unique(), key=str.casefold)
        selected = st.multiselect(label, options, key=f"tracker_filter_{label}")
        if selected:
            keep &= fields[label].isin(selected)
    return [entries[index] for index in fields.index[keep]]


def render_tracker(store: LeadStore) -> None:
    st.header("Saved Leads")
    st.caption("Record what prospects actually say before moving them to Confirmed problem, Buying interest, or Customer.")
    if st.session_state.get("tracker_notice"):
        st.success(st.session_state.pop("tracker_notice"))

    try:
        entries = store.all()
    except (sqlite3.Error, ValueError):
        st.error("The tracker could not be read. Check your database file and permissions, then reload.")
        return

    show_funnel()
    status_pipeline(entries, STATUSES)

    with st.expander("CSV backup and restore"):
        st.caption("Backups contain sources, notes, and statuses. Only restore a CSV that you exported and kept unchanged.")
        try:
            st.download_button(
                "Download CSV backup",
                data=store.export_csv().encode("utf-8"),
                file_name="customer_discovery_leads.csv",
                mime="text/csv",
                disabled=not entries,
            )
        except (sqlite3.Error, ValueError):
            st.error("The CSV could not be created. Try again when the database is available.")
        upload = st.file_uploader("Restore a tracker backup", type=["csv"], key="tracker_csv")
        if st.button("Restore backup", disabled=upload is None):
            try:
                new, skipped = store.import_csv(upload.getvalue())
            except (sqlite3.Error, ValueError) as error:
                st.error(str(error) if isinstance(error, ValueError) else "The tracker could not restore the backup. Try again.")
            else:
                st.session_state["tracker_notice"] = f"Restored {new} lead(s). Kept {skipped} existing record(s)."
                st.rerun()

    if not entries:
        state_message("Saved live leads will appear here.")
        return
    customers = sum(entry.status == "Customer" and bool(entry.notes.strip()) for entry in entries)
    st.metric("Customers recorded by your team", customers)
    matches = _matches(entries)
    st.caption(f"Showing {len(matches)} of {len(entries)} saved leads")
    if not matches:
        st.info("Adjust the filters to see more leads.")
    for lead_number, entry in enumerate(matches, 1):
        lead = entry.lead
        with st.expander(lead.name):
            st.text(f"{lead.location} · {lead.industry}")
            st.caption(f"{entry.status} · {lead.scores.strength} evidence")
            for source_number, source in enumerate(lead.sources, 1):
                st.text(source.title)
                st.link_button(f"Open source {lead_number}.{source_number}", source.url)
            with st.form(f"tracker_edit_{lead.id}"):
                status = st.selectbox(
                    "Status",
                    STATUSES,
                    index=STATUSES.index(entry.status),
                    key=f"tracker_status_{lead.id}",
                    help="Use Confirmed problem after direct confirmation, Buying interest after expressed interest, "
                         "and Customer after an actual agreement to use or buy the solution.",
                )
                notes = st.text_area(
                    "Conversation notes",
                    value=entry.notes,
                    max_chars=MAX_NOTES,
                    key=f"tracker_notes_{lead.id}",
                    placeholder="Record the date, their role, and what they confirmed or agreed to.",
                )
                if st.form_submit_button("Save status and notes"):
                    try:
                        store.update(lead.id, status, notes)
                    except ValueError as exc:
                        st.error(str(exc))
                    except sqlite3.Error:
                        st.error("The change could not be saved. Reload the tracker and try again.")
                    else:
                        st.session_state["tracker_notice"] = f"Updated {lead.name}."
                        st.rerun()
