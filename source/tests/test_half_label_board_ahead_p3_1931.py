"""P3-1931 (lacune du passage 632) : feuilles (ou tableau d'équipes) de MI-TEMPS, fin de la 2e mi-temps non lue : le contrôle
P2-1692 s'intitulait « P3 (fin de P4 non lue au tableau) … jusqu'à la fin de P4 », sans dire que P4 termine la MT2 du fichier
comparé → « P3 (fin de MT2, P4, non lue au tableau) … jusqu'à la fin de MT2 (P4) ». Fichiers de période : inchangé."""
from analytics.scoreboard_clock import period_sheets_vs_board

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, period, clock, left, right):
    return {"second": second, "period": period, "clock_seconds": clock, "home_score": left, "away_score": right,
            "ocr_confidence": 0.9}


# P1 à P2 lues jusqu'à leur fin (0:00), puis P3 lue jusqu'à 0:20, P4 jamais lue
OBS = ([_obs(10, 1, 170, 0, 0), _obs(20, 1, 160, 0, 0), _obs(170, 1, 1, 0, 0), _obs(175, 1, 0, 0, 0),
        _obs(200, 2, 170, 0, 0), _obs(210, 2, 160, 1, 0), _obs(370, 2, 1, 1, 0), _obs(375, 2, 0, 1, 0)]
       + [_obs(400, 3, 170, 1, 0), _obs(500, 3, 70, 1, 1), _obs(600, 3, 30, 1, 1), _obs(610, 3, 20, 1, 1)])


def test_mi_temps_2_libelle_mt2():
    out = period_sheets_vs_board({1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 0}}, OBS, "left", NAMES, halves=True)
    assert len(out) == 1, out
    assert out[0].startswith("P3 (fin de MT2, P4, non lue au tableau) : tableau lu en P3 0:20"), out
    assert "les feuilles de MT1 + MT2 comptent Granville 2 – 0 Lille jusqu'à la fin de MT2 (P4) : Lille a déjà plus" in out[0], out


def test_periodes_inchangees():
    out = period_sheets_vs_board({1: {"A": 0, "B": 0}, 2: {"A": 1, "B": 0}, 3: {"A": 1, "B": 0}}, OBS, "left", NAMES)
    assert any(o.startswith("P3 (fin de période non lue au tableau)") and "jusqu'à la fin de P3 :" in o for o in out), out
