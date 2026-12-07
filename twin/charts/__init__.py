"""FrED dashboards: the charts of the app, one file per panel.

    twin_panel.py    Digital Twin panel             build_dashboard(machine)
    app_panel.py     App panel (saved sessions)     build_playback_dashboard(machine), build_reaction_dashboard(machine)
    palette.py       colours shared by both
"""
from twin.charts.app_panel import build_playback_dashboard, build_reaction_dashboard
from twin.charts.twin_panel import build_dashboard


def build_dashboards(machine="mit") -> dict:
    """Every dashboard of the app by the name its panel asks for."""
    return {"twin": build_dashboard(machine), "playback": build_playback_dashboard(machine),
            "reaction": build_reaction_dashboard(machine)}


__all__ = ["build_dashboard", "build_playback_dashboard", "build_reaction_dashboard", "build_dashboards"]
