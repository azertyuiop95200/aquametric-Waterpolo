"""P3-2081 (sonde 648 `sonde_youtube_capture.py --parties 2 --lille-saut --recapture courte-avant --recapture-partie 1 --xml
--tableaux mt-ecart`) : tableau d'équipes de MT1 Granville 2 buts, 1 codé ; morceau absent du début de P2 où le tableau lu
passe de 1–0 à 1–1 (but de LILLE, d'ailleurs codé ensuite). L'en-tête et la section du tableau d'équipes disaient « morceau
absent … : un but a pu y être marqué, sans pouvoir être codé » comme cause de l'écart de Granville. Côtés du bandeau prouvés :
un morceau où seul le score d'une équipe sans écart monte n'est plus cité ; côtés inconnus ou bonne équipe : inchangé."""
from analytics.box_score import _coded_period_unfilmed_pieces

PIECE = {"periods": [2], "before": [1, 0], "after": [1, 1], "label": "début de Q2 → Q2 1:30"}


def test_piece_of_other_team_not_cited_when_sides_known():
    assert _coded_period_unfilmed_pieces([PIECE], 1, True, {"A"}, "left") == ""
    # équipe A à droite du bandeau : le score qui monte est le sien
    assert "un but a pu y être marqué" in _coded_period_unfilmed_pieces([PIECE], 1, True, {"A"}, "right")


def test_piece_kept_when_team_lacks_or_sides_unknown():
    assert "un but a pu y être marqué" in _coded_period_unfilmed_pieces([PIECE], 1, True, {"B"}, "left")
    assert "un but a pu y être marqué" in _coded_period_unfilmed_pieces([PIECE], 1, True, {"A"}, None)
    assert "un but a pu y être marqué" in _coded_period_unfilmed_pieces([PIECE], 2, False)
