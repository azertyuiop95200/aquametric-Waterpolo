"""P3-696 : nombres décimaux à la française dans les textes vus par l'utilisateur (« 0,6 % », pas « 0.6 % ») : info-bulle
de la carte d'occupation du suivi vidéo, état par partie du suivi."""
import numpy as np

from analytics.pool import Pool
from analytics.report import heatmap_svg
from services.tracking_setup import _part_line


def test_heatmap_tooltip_uses_decimal_comma():
    grid = np.zeros((20, 25))
    grid[3, 4] = 0.006
    svg = heatmap_svg(grid, Pool.for_category("Women"), "red")
    assert "0,6 % du temps" in svg and "0.6 % du temps" not in svg


def test_part_line_error_uses_decimal_comma():
    line = _part_line({"partie": 2, "debut_s": 0, "fin_s": 480, "statut": "suivie", "erreur_calibration_m": 0.234})
    assert "erreur 0,23 m" in line and "0.23" not in line



def test_tracking_team_colour_note_and_timeline_confidence_use_decimal_comma():
    from services.tracking_setup import MIN_TEAM_SEPARATION, team_split_note
    from services.unified_timeline import unified_timeline

    note = team_split_note({"separation_couleurs": MIN_TEAM_SEPARATION - 0.75})
    assert note and f"séparation {MIN_TEAM_SEPARATION - 0.75:.1f}".replace(".", ",") in note
    out = unified_timeline(video_actions=[{"second": 12, "label": "tir", "confidence": 0.85}])
    detail = str(out)
    assert "confiance 0,85" in detail and "confiance 0.85" not in detail
