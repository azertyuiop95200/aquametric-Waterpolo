"""P2-1692 (sonde du passage 609 : `--chevauchement --chevauchement-variante chrono --tableaux ecart`, vidéo arrêtée à
P1 0:20) : tableau d'équipes de P1 « Granville 2 – 0 Lille » alors que le tableau de score lisait déjà 1–1 en P1 (but de
Lille vu) : rien n'était dit, le contrôle P2-1565 / P2-1566 n'utilisant que la lecture de FIN de période. Un score ne
redescend pas : un tableau lu pendant la période qui compte déjà plus de buts qu'à la fin d'après les feuilles est dit."""
from analytics.scoreboard_clock import period_sheets_vs_board

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, period, clock, left, right):
    return {"second": second, "period": period, "clock_seconds": clock, "home_score": left, "away_score": right,
            "ocr_confidence": 0.9}


OBS = [_obs(10, 1, 170, 0, 0), _obs(60, 1, 120, 1, 0), _obs(70, 1, 110, 1, 0), _obs(170, 1, 30, 1, 1),
       _obs(180, 1, 20, 1, 1)]


def test_tableau_deja_en_avance_dit():
    out = period_sheets_vs_board({1: {"A": 2, "B": 0}}, OBS, "left", NAMES, source="tableau")
    assert out == ["P1 (fin de période non lue au tableau) : tableau lu en P1 0:20 (180 s de vidéo) Granville 1–1 Lille, "
                   "alors que le tableau d'équipes de P1 compte Granville 2 – 0 Lille jusqu'à la fin de P1 : Lille a déjà "
                   "plus de buts au tableau de score que dans le tableau d'équipes — tableau d'équipes ou lecture du "
                   "tableau de score à vérifier (un score ne redescend pas ; rien n'est corrigé)."], out
    out = period_sheets_vs_board({1: {"A": 2, "B": 0}}, OBS, None, NAMES)
    assert len(out) == 1 and "1–1 (gauche–droite du bandeau, équipes non lues)" in out[0] \
        and "la feuille de P1 compte Granville 2 – 0 Lille" in out[0] and "feuille ou lecture du tableau" in out[0], out


def test_rien_si_le_tableau_compte_moins_ou_lecture_isolee():
    # buts marqués après la dernière lecture : pas un écart
    assert period_sheets_vs_board({1: {"A": 2, "B": 1}}, OBS, "left", NAMES) == []
    assert period_sheets_vs_board({1: {"A": 1, "B": 3}}, OBS, None, NAMES) == []
    # 1–1 lu une seule fois (non confirmé) : la dernière lecture confirmée est 1–0, rien
    isolated = OBS[:3] + [_obs(180, 1, 20, 1, 1)]
    assert period_sheets_vs_board({1: {"A": 2, "B": 0}}, isolated, "left", NAMES) == []
    # côtés inconnus mais une attribution possible (1–0 lu, feuille 0 – 2 : Lille à gauche) : rien
    assert period_sheets_vs_board({1: {"A": 0, "B": 2}}, OBS[:3], None, NAMES) == []


def test_mi_temps_lecture_de_p1():
    out = period_sheets_vs_board({1: {"A": 2, "B": 0}, 2: {"A": 0, "B": 0}}, OBS, "left", NAMES, halves=True)
    # P3-1931 : la fin de P2 est la fin de MT1 (libellé de mi-temps)
    assert out == ["P1 (fin de MT1, P2, non lue au tableau) : tableau lu en P1 0:20 (180 s de vidéo) Granville 1–1 Lille, alors "
                   "que la feuille de MT1 compte Granville 2 – 0 Lille jusqu'à la fin de MT1 (P2) : Lille a déjà plus de buts au "
                   "tableau de score que sur les feuilles — feuille ou lecture du tableau à vérifier (un score ne redescend "
                   "pas ; rien n'est corrigé)."], out
