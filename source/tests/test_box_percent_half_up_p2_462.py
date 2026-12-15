"""P2-462 : réussite au tir d'une feuille de totaux arrondie au pair (1 but / 8 tirs = « 12 % ») alors que le rapport
statistique arrondit moitié vers le haut (13 %, P2-192 / P1-459) : comparatif, tableur des équipes, points clés."""
from analytics import box_score

ROWS = [{"equipe": "A", "joueur": "7", "nom": "", "buts": 1, "tirs": 8},
        {"equipe": "B", "joueur": "3", "nom": "", "buts": 3, "tirs": 8}]
NAMES = {"A": "Metz", "B": "Nice"}


def test_comparison_and_csv_half_up():
    assert "13 %" in box_score.comparison_html(ROWS, NAMES)
    assert "12 %" not in box_score.comparison_html(ROWS, NAMES)
    line = [l for l in box_score.teams_csv(ROWS, NAMES).splitlines() if l.startswith("Réussite")][0]
    assert line.split(",")[1:] == ["13", "38"]


def test_key_points_half_up():
    text = " ".join(box_score.key_points(ROWS, NAMES))
    assert "Metz 13 % (1/8)" in text and "Nice 38 % (3/8)" in text
