"""Small Three.js scenes with local SVG fallbacks."""
import json
from pathlib import Path

import streamlit as st
from streamlit.components.v1 import html

from ui.theme import PALETTE, is_light

TEMPLATE = Path(__file__).with_name("scene.html").read_text(encoding="utf-8")


def render_scene(kind, height, candidates=0):
    reduced = bool(st.session_state.get("reduced_motion", False))
    if kind == "background" and reduced:
        return
    options = {"kind": kind, "candidates": min(12, max(0, int(candidates))), "reduce": reduced}
    markup = (TEMPLATE.replace("__OPTIONS__", json.dumps(options))
              .replace("__PALETTE__", PALETTE)
              .replace("__THEME__", "light" if is_light() else "dark"))
    html(markup, height=height, tab_index=-1)
