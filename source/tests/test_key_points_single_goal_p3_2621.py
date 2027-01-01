"""P3-2621 (sonde 702) : points clés d'une feuille de totaux — « Meilleure buteuse Lille : #9 (1 but sur les 1 de
l'équipe) » → « (le seul but de l'équipe) »."""
from analytics import box_score

NAMES = {"A": "Granville", "B": "Lille"}


def test_single_team_goal_wording():
    rows = [{"equipe": "A", "joueur": "4", "buts": 1, "tirs": 2}, {"equipe": "A", "joueur": "7", "buts": 1, "tirs": 3},
            {"equipe": "B", "joueur": "9", "buts": 1, "tirs": 2}]
    pts = " ".join(box_score.key_points(rows, NAMES))
    assert "Meilleure buteuse Lille : #9 (le seul but de l'équipe)." in pts
    assert "sur les 1 de" not in pts
    assert "(1 but chacune sur les 2 de l'équipe)" in pts
