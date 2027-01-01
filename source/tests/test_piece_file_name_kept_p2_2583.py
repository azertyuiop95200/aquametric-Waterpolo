"""P2-2583 (sonde 698 `sonde_deux_fichiers.py --trois --duree 7:00 --lille-goal-unfilmed --tableaux ecart`) : contrôle du
tableau d'équipes de P2 « morceau absent de la vidéo (début de P2 → P2 5:58, au passage du fichier 1 au fichier 2
« P2.mp4 ») » : le fichier s'appelle « Q2.mp4 » (la conversion Q → P des périodes réécrivait le nom du fichier)."""
from analytics.app_bridge import unfilmed_goal_pieces
from analytics.box_score import _coded_period_unfilmed_pieces

DIAG = {"unfilmed_gaps": [{"kind": "period_start", "period": 1, "clock_before": None, "clock_after": 358,
                           "score_before": [1, 0], "score_after": [1, 1],
                           "file_switch": {"from": 1, "to": 2, "name": "Q2.mp4", "offset": 90.0}}]}


def test_file_name_not_rewritten():
    pieces = unfilmed_goal_pieces(DIAG)
    assert "« Q2.mp4 »" in pieces[0]["label"]
    txt = _coded_period_unfilmed_pieces(pieces, 2, False)
    assert "début de P2 → P2 5:58, au passage du fichier 1 au fichier 2 « Q2.mp4 »" in txt, txt
    assert "P2.mp4" not in txt
