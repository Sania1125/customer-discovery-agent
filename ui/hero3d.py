"""Isolated WebGL enhancement with a self-contained, code-drawn fallback."""
from pathlib import Path

import streamlit as st
from streamlit.components.v1 import html

from ui.theme import PALETTE, is_light

HERO = Path(__file__).with_name("hero.html").read_text(encoding="utf-8")


def search_hero(reduced):
    markup = HERO.replace("__PALETTE__", PALETTE).replace("__THEME__", "light" if is_light() else "dark")
    with st.container(key="discovery_hero"):
        html(markup.replace("__REDUCED__", "true" if reduced else "false"), height=448, tab_index=0)
