"""Static theme for Search and Saved Leads."""
from pathlib import Path

import streamlit as st

PALETTE = Path(__file__).with_name("palette.css").read_text(encoding="utf-8")
STYLE_PATH = Path(__file__).with_name("dashboard.css")


def load_theme(reduced):
    motion = ':root{--motion:0s;--enter:0s;--shine:0s} .mr-pipeline li,[class*="st-key-lead_card_"]{animation:none!important} [class*="st-key-lead_card_"]:hover{transform:none!important}' if reduced else ""
    dark, light = PALETTE.split(':root[data-market-theme="light"]', 1)
    palette = dark + (':root' + light if is_light() else '')
    styles = STYLE_PATH.read_text(encoding="utf-8")
    st.markdown(f"<style>{styles}\n{palette}\n{motion}</style>", unsafe_allow_html=True)


def is_light():
    return bool(st.session_state.get("market_light", False))
