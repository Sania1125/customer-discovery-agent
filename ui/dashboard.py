"""Render the static dashboard theme and animated market illustration."""
from base64 import b64encode
from functools import lru_cache
from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).resolve().parent


@lru_cache(maxsize=1)
def _hero_markup():
    markup = (ASSETS / "hero.html").read_text(encoding="utf-8")
    artwork = b64encode((ASSETS / "market-hero.jpg").read_bytes()).decode("ascii")
    return markup.replace("__MARKET_ARTWORK__", artwork)


def load_dashboard_theme():
    st.html(ASSETS / "dashboard.css")


def show_search_hero():
    st.html(_hero_markup())
