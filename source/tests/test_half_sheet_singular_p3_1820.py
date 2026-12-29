"""P3-1820 : contrôle feuilles de mi-temps / tableau lu en fin de P2 : « Fin de P2 : feuilles de MT1 … » alors que la 1re mi-temps
n'a qu'un fichier (MT1.csv ; sonde 622 `sonde_youtube_capture.py --parties 2 --xml --feuilles mt-ecart`). Maintenant « feuille
de MT1 » ; le cumul des deux mi-temps reste « feuilles de MT1 + MT2 »."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.scoreboard_clock import period_sheets_vs_board

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, period, clock, left, right):
    return {"second": second, "period": period, "clock_seconds": clock, "home_score": left, "away_score": right,
            "ocr_confidence": 0.85}


OBS = [_obs(5, 1, 85, 0, 0), _obs(40, 1, 50, 1, 0), _obs(89.9, 1, 0, 1, 0),
       _obs(100, 2, 80, 1, 0), _obs(170, 2, 10, 1, 1), _obs(179.9, 2, 0, 1, 1),
       _obs(200, 3, 80, 1, 1), _obs(269.9, 3, 0, 1, 1), _obs(280, 4, 80, 1, 1), _obs(350, 4, 10, 1, 1),
       _obs(359.9, 4, 0, 1, 1)]


def test_one_file_in_first_half_is_singular():
    msgs = period_sheets_vs_board({1: {"A": 2, "B": 1}}, OBS, a_side="left", names=NAMES, halves=True)
    assert msgs == ["Fin de P2 : feuille de MT1 Granville 2 – 1 Lille, tableau lu à la fin de P2 (P2 0:00, 179,9 s de vidéo) "
                    "Granville 1–1 Lille — feuille ou lecture du tableau à vérifier (rien n'est corrigé)."]


def test_both_halves_stay_plural():
    msgs = period_sheets_vs_board({1: {"A": 1, "B": 1}, 2: {"A": 1, "B": 0}}, OBS, a_side="left", names=NAMES, halves=True)
    assert len(msgs) == 1 and msgs[0].startswith("Fin de P4 : feuilles de MT1 + MT2 Granville 2 – 1 Lille")
