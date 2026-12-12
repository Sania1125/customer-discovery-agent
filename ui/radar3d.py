"""Present scanning motion and already observed candidate blips."""
from ui.scene3d import render_scene


def show_radar(candidates=0):
    render_scene("radar", 96, candidates)
