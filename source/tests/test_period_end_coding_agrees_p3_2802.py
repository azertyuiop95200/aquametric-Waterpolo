"""P3-2802 (sonde 720 `sonde_youtube_capture.py --vitesse 1 --lien-doublon --feuilles mt-juste --tableaux ecart --xml --duree 8`) :
page résultat / rapport exporté — « Buts du tableau d'équipes de P1 : 2–1, alors que le tableau de score affichait 1–1 à la fin
de P1 (chrono à 0:00) : à vérifier (tableau d'équipes ou lecture du tableau de score). » taisait que le codage de P1 compte aussi
1–1, comme le tableau lu (la page Statistiques le dit, P3-2780). Rien n'est corrigé."""
from analytics.app_bridge import score_check

OCR = {"left": 1, "right": 1, "second": 89.8}
TEAM = {1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}, "doc": "tableau"}
END = {"period": 1, "clock": 0.0, "second": 89.8, "later_periods": [2, 3, 4]}


def _msg(goals, a_side="left"):
    return score_check({"A": 2, "B": 1}, OCR, source="feuille", a_side=a_side, video_end=dict(END),
                       sheet_period_goals=goals)["message"]


def test_coding_agrees_with_board_at_period_end():
    msg = _msg({**TEAM, "coded": {1: {"A": 1, "B": 1}}})
    assert ("alors que le tableau de score affichait 1–1 à la fin de P1 (chrono à 0:00) : à vérifier (tableau d'équipes ou "
            "lecture du tableau de score). Le codage compte aussi 1–1 jusqu'à la fin de P1, comme le tableau lu : le tableau "
            "d'équipes est plutôt à vérifier.") in msg, msg
    sheet = {k: v for k, v in TEAM.items() if k != "doc"}
    msg = score_check({"A": 2, "B": 1}, OCR, source="feuille", a_side="left", video_end=dict(END),
                      sheet_period_goals={**sheet, "coded": {1: {"A": 1, "B": 1}}})["message"]
    assert "Le codage compte aussi 1–1 jusqu'à la fin de P1, comme le tableau lu : la feuille est plutôt à vérifier." in msg, msg


def test_nothing_otherwise():
    base = _msg(TEAM)
    assert "Le codage compte aussi" not in base
    for coded in ({1: {"A": 2, "B": 1}}, {2: {"A": 1, "B": 1}}):  # codage différent du tableau lu, P1 non codée
        assert _msg({**TEAM, "coded": coded}) == base
    assert "Le codage compte aussi" not in _msg({**TEAM, "coded": {1: {"A": 1, "B": 1}}}, a_side=None)  # côtés non prouvés
