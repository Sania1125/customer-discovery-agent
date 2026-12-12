"""Render the decorative page constellation."""
import streamlit as st

from ui.scene3d import render_scene


def show_background():
    with st.container(key="market_particle_frame"):
        render_scene("background", 0)
