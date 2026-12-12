"""Static theme for Search and Saved Leads."""
from pathlib import Path

import streamlit as st

STYLE = Path(__file__).with_name("dashboard.css").read_text(encoding="utf-8")


def load_theme(reduced):
    motion = '<style>:root{--motion:0s;--enter:0s;--shine:0s} .mr-pipeline li,[class*="st-key-lead_card_"]{animation:none!important} [class*="st-key-lead_card_"]:hover{transform:none!important}</style>' if reduced else ""
    theme_type = getattr(getattr(st.context, "theme", None), "type", None)
    palette = STYLE.replace(':root[data-market-theme="light"]', ':root') if theme_type == "light" else STYLE
    st.markdown(f"<style>{palette}</style>{motion}", unsafe_allow_html=True)
