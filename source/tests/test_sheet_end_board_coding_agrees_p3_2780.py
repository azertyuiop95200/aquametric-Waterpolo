"""P3-2780 (sonde 718 `sonde_un_fichier_pause.py --pause 30 --q3-codage --q3-oubli --feuilles ecart --tableaux mt-ecart
--xlsx fichiers --duree 8`) : feuille de P1 « Granville 2 – 0 », tableau lu en fin de P1 1–0, codage de P1 1–0. La ligne « P1 »
concluait « la feuille est plutôt à vérifier » (P3-2705) et la ligne « Fin de P1 », juste après, « feuille ou lecture du
tableau à vérifier » : deux conclusions différentes pour le même constat."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.scoreboard_clock import period_sheets_vs_board
from match_stats_routes import _coded_period_goals

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, period, clock, left, right):
    return {"second": second, "period": period, "clock_seconds": clock, "home_score": left, "away_score": right,
            "ocr_confidence": 0.85}


OBS = [_obs(5, 1, 85, 0, 0), _obs(40, 1, 50, 1, 0), _obs(89.9, 1, 0, 1, 0), _obs(95, 1, 0, 1, 0),
       _obs(120, 2, 80, 1, 0), _obs(170, 2, 30, 1, 1)]


def test_coding_agrees_with_board_at_period_end():
    msgs = period_sheets_vs_board({1: {"A": 2, "B": 0}}, OBS, a_side="left", names=NAMES,
                                  coded={1: {"A": 1, "B": 0}, 2: {"A": 0, "B": 1}})
    assert len(msgs) == 1
    assert msgs[0].startswith("Fin de P1 : feuille de P1 Granville 2 – 0 Lille, tableau lu à la fin de P1")
    assert msgs[0].endswith("Granville 1–0 Lille — le codage compte aussi Granville 1 – 0 Lille jusqu'à P1, comme le "
                            "tableau lu : la feuille est plutôt à vérifier (rien n'est corrigé).")
    team = period_sheets_vs_board({1: {"A": 2, "B": 0}}, OBS, a_side="left", names=NAMES, source="tableau",
                                  coded={1: {"A": 1, "B": 0}})
    assert "le codage compte aussi Granville 1 – 0 Lille jusqu'à P1" in team[0]
    assert "le tableau d'équipes est plutôt à vérifier" in team[0]


def test_unchanged_otherwise():
    base = period_sheets_vs_board({1: {"A": 2, "B": 0}}, OBS, a_side="left", names=NAMES)
    assert "feuille ou lecture du tableau à vérifier" in base[0]
    # Codage différent du tableau lu, période non codée, côtés non prouvés : inchangé.
    assert period_sheets_vs_board({1: {"A": 2, "B": 0}}, OBS, a_side="left", names=NAMES,
                                  coded={1: {"A": 2, "B": 0}}) == base
    assert period_sheets_vs_board({1: {"A": 2, "B": 0}}, OBS, a_side="left", names=NAMES, coded={2: {"A": 0, "B": 1}}) == base
    blind = period_sheets_vs_board({1: {"A": 2, "B": 0}}, OBS, names=NAMES)
    assert period_sheets_vs_board({1: {"A": 2, "B": 0}}, OBS, names=NAMES, coded={1: {"A": 1, "B": 0}}) == blind


def test_coded_period_goals():
    events = [{"periode": 1, "type": "tir", "issue": "but", "equipe": "A"},
              {"periode": 2, "type": "faute", "equipe": "B"},
              {"periode": 5, "type": "tir", "issue": "but", "equipe": "B", "situation": "tirs_au_but"}]
    assert _coded_period_goals(events) == {1: {"A": 1, "B": 0}, 2: {"A": 0, "B": 0}}


# P3-2781 (sonde 718 `sonde_youtube_capture.py --parties 2 --sans-but-lille --feuilles ecart --tableaux mt-ecart --xml
# --xml-decalage 3 --xlsx classeur --duree 8`) : fin de P1 non lue, tableau lu ensuite en P2 1:30 « 1–0 » alors que la feuille
# de P1 compte 2 – 0 ; le codage de P1 compte déjà 1 but de Granville, autant que ce tableau : la feuille est plutôt en cause.
OBS_LATER = [_obs(5, 1, 85, 0, 0), _obs(20, 1, 70, 1, 0), _obs(40, 1, 50, 1, 0),
             _obs(90, 2, 90, 1, 0), _obs(100, 2, 80, 1, 0), _obs(110, 2, 70, 1, 0)]


def test_board_read_later_bounds_coding():
    base = period_sheets_vs_board({1: {"A": 2, "B": 0}}, OBS_LATER, a_side="left", names=NAMES)
    assert base and "(un score ne redescend pas ; rien n'est corrigé)." in base[0]
    msgs = period_sheets_vs_board({1: {"A": 2, "B": 0}}, OBS_LATER, a_side="left", names=NAMES,
                                  coded={1: {"A": 1, "B": 0}, 2: {"A": 0, "B": 0}})
    assert msgs == [base[0].replace("(un score ne redescend pas ; rien n'est corrigé).",
                                    "(un score ne redescend pas ; le codage compte déjà Granville 1 but jusqu'à P1, autant que "
                                    "ce tableau lu ensuite : la feuille est plutôt à vérifier ; rien n'est corrigé).")]
    # Codage au-dessous du tableau lu ensuite (but non codé possible), période non codée : inchangé.
    assert period_sheets_vs_board({1: {"A": 2, "B": 0}}, OBS_LATER, a_side="left", names=NAMES,
                                  coded={1: {"A": 0, "B": 0}}) == base
    assert period_sheets_vs_board({1: {"A": 2, "B": 0}}, OBS_LATER, a_side="left", names=NAMES,
                                  coded={2: {"A": 1, "B": 0}}) == base
