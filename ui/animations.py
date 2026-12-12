"""Decorative progress and save feedback."""
import streamlit as st


def radar():
    st.markdown(
        '<div class="mr-loading" aria-hidden="true"><div class="mr-radar"></div>'
        '<div class="mr-skeleton"><i></i><i></i><i></i></div></div>',
        unsafe_allow_html=True,
    )


def discovery_stage(message):
    if message.startswith("Interpreting"):
        return "Interpreting the brief and generating queries"
    if message.startswith("Checking evidence"):
        return "Collecting evidence · " + message.removeprefix("Checking evidence for ")
    return message


def celebrate_save():
    st.markdown('<div class="mr-confetti" aria-hidden="true">' + "<i></i>" * 7 + "</div>",
                unsafe_allow_html=True)
