"""Accessible presentation of existing scores, records, and states."""
from collections import Counter
from html import escape

import streamlit as st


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
