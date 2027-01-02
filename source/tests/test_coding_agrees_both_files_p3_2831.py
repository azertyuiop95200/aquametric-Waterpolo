"""P3-2831 (sonde 723 `sonde_un_fichier_pause.py --pause 30 --reimport-after-parts --position 1 --tm-exclusion --feuilles ecart
--tableaux ecart --xlsx classeur --duree 8`) : page résultat / rapport exporté — « … Le codage compte aussi 1–0 jusqu'à la fin de
P1, comme ce tableau : la feuille est plutôt à vérifier. » taisait que le tableau d'équipes importé compte exactement les mêmes
buts que la feuille en P1 (même écart avec le tableau lu et le codage). Rien n'est corrigé."""
from analytics.app_bridge import score_check

OCR = {"left": 1, "right": 1, "second": 89.8}
TEAM = {1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}, "doc": "tableau"}
END = {"period": 1, "clock": 0.0, "second": 89.8, "later_periods": [2, 3, 4]}
CODED = {1: {"A": 1, "B": 1}}


def _msg(goals):
    return score_check({"A": 2, "B": 1}, OCR, source="feuille", a_side="left", video_end=dict(END),
                       sheet_period_goals=goals)["message"]


def test_other_file_with_same_goals_named():
    same = {"halves": False, 1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}}
    msg = _msg({**TEAM, "coded": CODED, "other": same})
    assert ("Le codage compte aussi 1–1 jusqu'à la fin de P1, comme le tableau lu : le tableau d'équipes et les feuilles par "
            "joueuse (même score jusqu'à P1) sont plutôt à vérifier.") in msg, msg
    sheet = {k: v for k, v in TEAM.items() if k != "doc"}
    msg = _msg({**sheet, "coded": CODED, "other": same})
    assert ("comme le tableau lu : la feuille et le tableau d'équipes (même score jusqu'à P1) sont plutôt à "
            "vérifier.") in msg, msg


def test_unchanged_when_other_file_differs():
    base = _msg({**TEAM, "coded": CODED})
    for other in ({"halves": False, 1: {"A": 1, "B": 1}}, {"halves": True, 1: {"A": 2, "B": 1}}, {"halves": False}):
        msg = _msg({**TEAM, "coded": CODED, "other": other})
        assert "même score jusqu'à" not in msg, msg
    assert "le tableau d'équipes est plutôt à vérifier." in base
