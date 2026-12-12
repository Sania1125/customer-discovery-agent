"""Isolated WebGL enhancement with a self-contained, code-drawn fallback."""
from pathlib import Path

from streamlit.components.v1 import html

HERO = Path(__file__).with_name("hero.html").read_text(encoding="utf-8")


def search_hero(reduced):
    html(HERO.replace("__REDUCED__", "true" if reduced else "false"), height=392, tab_index=0)
