"""P2-2691 (sonde 709 `sonde_youtube_capture.py --parties 2 --debut 30 --recapture courte-avant --feuilles mt-ecart
--tableaux juste --xml --xlsx fichiers --duree 7`) : feuille par joueuse de MT1 « Granville 2 – 1 », tableau d'équipes par
QUARTS (P1 1–0, P2 0–1) et tableau de score lu 1–1 en fin de P2. Avant : « feuille ou lecture du tableau à vérifier » et
« MT1 : Granville 2 buts sur la feuille de MT1, 1 codé » sans dire que le tableau d'équipes compte comme le tableau lu /
le codage (découpages différents : quarts contre mi-temps, autre fichier ignoré)."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.scoreboard_clock import period_sheets_vs_board
from match_stats_routes import _other_period_goals

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, period, clock, left, right):
    return {"second": second, "period": period, "clock_seconds": clock, "home_score": left, "away_score": right,
            "ocr_confidence": 0.85}


OBS = [_obs(5, 1, 85, 0, 0), _obs(40, 1, 50, 1, 0), _obs(89.9, 1, 0, 1, 0),
       _obs(100, 2, 80, 1, 0), _obs(170, 2, 10, 1, 1), _obs(179.9, 2, 0, 1, 1)]


def test_quarters_summed_into_halves():
    team = {1: {"A": 1, "B": 0}, 2: {"A": 0, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 1, "B": 0}, "doc": "tableau"}
    assert _other_period_goals(team, True) == {1: {"A": 1, "B": 1}, 2: {"A": 1, "B": 0}}
    assert _other_period_goals(team, False) == {1: {"A": 1, "B": 0}, 2: {"A": 0, "B": 1}, 3: {"A": 0, "B": 0},
                                                4: {"A": 1, "B": 0}}
    # Quart sans ses buts : sa mi-temps n'est pas reconstituée (jamais zéro supposé).
    assert _other_period_goals({1: {"A": 1, "B": 0}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}, True) == {
        2: {"A": 0, "B": 0}}
    # Mi-temps contre quarts : impossible à découper.
    assert _other_period_goals({1: {"A": 1, "B": 1}, "halves": True}, False) is None


def test_other_file_agrees_with_board():
    msgs = period_sheets_vs_board({1: {"A": 2, "B": 1}}, OBS, a_side="left", names=NAMES, halves=True,
                                  other={1: {"A": 1, "B": 1}})
    assert msgs == ["Fin de P2 : feuille de MT1 Granville 2 – 1 Lille, tableau lu à la fin de P2 (P2 0:00, 179,9 s de vidéo) "
                    "Granville 1–1 Lille — le tableau d'équipes de la 1re mi-temps compte Granville 1 – 1 Lille, comme le "
                    "tableau lu : la feuille est plutôt à vérifier (rien n'est corrigé)."]
    team = period_sheets_vs_board({1: {"A": 2, "B": 1}}, OBS, a_side="left", names=NAMES, halves=True, source="tableau",
                                  other={1: {"A": 1, "B": 1}})
    assert "la feuille par joueuse de la 1re mi-temps compte Granville 1 – 1 Lille" in team[0]
    assert "le tableau d'équipes est plutôt à vérifier" in team[0]


def test_unchanged_otherwise():
    base = period_sheets_vs_board({1: {"A": 2, "B": 1}}, OBS, a_side="left", names=NAMES, halves=True)
    assert "feuille ou lecture du tableau à vérifier" in base[0]
    # Autre fichier différent du tableau lu, côtés du bandeau non prouvés : inchangé.
    assert period_sheets_vs_board({1: {"A": 2, "B": 1}}, OBS, a_side="left", names=NAMES, halves=True,
                                  other={1: {"A": 2, "B": 1}}) == base
    blind = period_sheets_vs_board({1: {"A": 2, "B": 1}}, OBS, names=NAMES, halves=True)
    assert period_sheets_vs_board({1: {"A": 2, "B": 1}}, OBS, names=NAMES, halves=True,
                                  other={1: {"A": 1, "B": 1}}) == blind
