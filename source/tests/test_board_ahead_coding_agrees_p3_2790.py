"""P3-2790 (sonde 719 `sonde_deux_fichiers.py --trois --code-lille 6:30 --feuilles mt-ecart --tableaux juste --xlsx fichiers
--duree 8:00`) : fin de période non lue, tableau lu PENDANT la période « Granville 3–2 Lille » alors que les feuilles de MT1 +
MT2 comptent Lille 1 jusqu'à la fin de MT2 ; le codage compte déjà 2 buts de Lille, autant que ce tableau : la ligne disait
seulement « feuille ou lecture du tableau à vérifier » sans citer le codage qui tranche."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.scoreboard_clock import period_sheets_vs_board

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, period, clock, left, right):
    return {"second": second, "period": period, "clock_seconds": clock, "home_score": left, "away_score": right,
            "ocr_confidence": 0.85}


OBS = [_obs(5, 1, 85, 0, 0), _obs(20, 1, 70, 1, 0), _obs(40, 1, 50, 1, 0), _obs(50, 1, 40, 1, 0)]
TAIL = "(un score ne redescend pas ; rien n'est corrigé)."


def test_coding_backs_board_ahead():
    base = period_sheets_vs_board({1: {"A": 0, "B": 0}}, OBS, a_side="left", names=NAMES)
    assert len(base) == 1 and "Granville a déjà plus de buts au tableau de score" in base[0] and base[0].endswith(TAIL)
    msgs = period_sheets_vs_board({1: {"A": 0, "B": 0}}, OBS, a_side="left", names=NAMES, coded={1: {"A": 1, "B": 0}})
    assert msgs == [base[0].replace(TAIL, "(un score ne redescend pas ; le codage compte aussi Granville 1 but avant la fin "
                                          "de P1, au moins autant que ce tableau lu : la feuille est plutôt à vérifier ; "
                                          "rien n'est corrigé).")]
    team = period_sheets_vs_board({1: {"A": 0, "B": 0}}, OBS, a_side="left", names=NAMES, source="tableau",
                                  coded={1: {"A": 1, "B": 0}})
    assert "le tableau d'équipes est plutôt à vérifier" in team[0]


def test_unchanged_otherwise():
    base = period_sheets_vs_board({1: {"A": 0, "B": 0}}, OBS, a_side="left", names=NAMES)
    # Codage au-dessous du tableau lu, période non codée, côtés non prouvés : inchangé.
    assert period_sheets_vs_board({1: {"A": 0, "B": 0}}, OBS, a_side="left", names=NAMES,
                                  coded={1: {"A": 0, "B": 0}}) == base
    assert period_sheets_vs_board({1: {"A": 0, "B": 0}}, OBS, a_side="left", names=NAMES,
                                  coded={2: {"A": 1, "B": 0}}) == base
    blind = period_sheets_vs_board({1: {"A": 0, "B": 0}}, OBS, names=NAMES)
    assert period_sheets_vs_board({1: {"A": 0, "B": 0}}, OBS, names=NAMES, coded={1: {"A": 1, "B": 0}}) == blind
