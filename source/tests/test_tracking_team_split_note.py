"""P1-96 : attribution des équipes du suivi vidéo signalée non fiable quand les couleurs de bonnet ne se séparent pas."""
import numpy as np
import pytest

from services.tracking_setup import team_split_note


def test_well_separated_teams_need_no_warning():
    assert team_split_note({"separation_couleurs": 14.5, "tailles_clusters": [140, 120]}) is None
    assert team_split_note({}) is None and team_split_note(None) is None


def test_low_separation_or_tiny_cluster_is_flagged():
    note = team_split_note({"separation_couleurs": 1.6, "tailles_clusters": [200, 190]})
    assert note and "NON FIABLE" in note and "1.6" in note
    note = team_split_note({"separation_couleurs": 9.0, "tailles_clusters": [380, 20]})
    assert note and "5 %" in note


def test_threshold_matches_measured_colour_clouds():
    cv2 = pytest.importorskip("cv2")  # noqa: F841
    from analytics.teams import fit_team_colours
    rng = np.random.default_rng(0)
    one = [rng.normal([120, 128, 128], [15, 5, 5]) for _ in range(400)]           # une seule couleur vue
    two = ([rng.normal([100, 128, 128], [15, 5, 5]) for _ in range(200)]           # deux bonnets de teintes proches
           + [rng.normal([150, 128, 128], [15, 5, 5]) for _ in range(200)])
    m1, m2 = fit_team_colours(one), fit_team_colours(two)
    assert team_split_note({"separation_couleurs": m1["separation"], "tailles_clusters": m1["sizes"]}) is not None
    assert team_split_note({"separation_couleurs": m2["separation"], "tailles_clusters": m2["sizes"]}) is None
