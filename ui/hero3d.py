"""Isolated WebGL enhancement with a self-contained, code-drawn fallback."""
from pathlib import Path

from streamlit.components.v1 import html

from ui.theme import PALETTE, is_light

HERO = Path(__file__).with_name("hero.html").read_text(encoding="utf-8")


def search_hero(reduced):
    markup = HERO.replace("__PALETTE__", PALETTE).replace("__THEME__", "light" if is_light() else "dark")
    html(markup.replace("__REDUCED__", "true" if reduced else "false"), height=392, tab_index=0)
