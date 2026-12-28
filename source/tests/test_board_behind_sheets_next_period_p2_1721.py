"""P2-1721 / P3-1722 (sonde du passage 612, `sonde_youtube_capture.py --parties 2 --sans-but-lille --tableaux ecart --feuilles
ecart`) : lien en deux parties, partie 1 arrêtée à Q1 0:40 (1–0), partie 2 commencée à Q2 1:30 (1–0) ; feuille / tableau
d'équipes de P1 : 2–0. P2-1721 : le tableau lu au début de P2 compte MOINS que la feuille de P1 (un score ne redescend pas) :
rien n'était dit pour P1 (seul le tableau en avance l'était, P2-1692). P3-1722 : fin de P2 lue au tableau (chrono 0:00) :
la cause « but marqué à la fin de P2 après la dernière lecture » était impossible."""
from analytics.app_bridge import score_check
from analytics.scoreboard_clock import period_sheets_vs_board

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, period, clock, left, right):
    return {"second": second, "period": period, "clock_seconds": clock, "home_score": left, "away_score": right,
            "ocr_confidence": 0.9}


OBS = ([_obs(t, 1, 90 - t, 0 if t < 30 else 1, 0) for t in range(0, 51, 7)]
       + [_obs(90 + t, 2, 90 - t, 1, 0 if t < 40 else 1) for t in range(0, 91, 7)])
P = {1: {"A": 2, "B": 0}, 2: {"A": 0, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}


def test_tableau_de_la_periode_suivante_en_dessous_de_la_feuille():
    out = period_sheets_vs_board(P, OBS, a_side="left", names=NAMES)
    assert out[0] == ("P1 (fin de période non lue au tableau) : tableau lu ensuite en P2 1:30 (90 s de vidéo) Granville 1–0 "
                      "Lille, alors que la feuille de P1 compte Granville 2 – 0 Lille jusqu'à la fin de P1 : Granville a moins "
                      "de buts au tableau de score pendant P2 que sur les feuilles à la fin de P1 — feuille ou lecture du "
                      "tableau à vérifier (un score ne redescend pas ; rien n'est corrigé)."), out
    team = period_sheets_vs_board(P, OBS, a_side="left", names=NAMES, source="tableau")
    assert team[0].startswith("P1 (fin de période non lue au tableau) : tableau lu ensuite en P2 1:30") and \
        "le tableau d'équipes de P1 compte Granville 2 – 0 Lille" in team[0], team


def test_feuille_juste_ou_buts_marques_plus_tard_rien():
    juste = {**P, 1: {"A": 1, "B": 0}}
    assert not [m for m in period_sheets_vs_board(juste, OBS, a_side="left", names=NAMES) if m.startswith("P1 (")]
    # côtés inconnus : 1–0 lu, feuille 1–0 dans un ordre ou l'autre : rien
    assert not [m for m in period_sheets_vs_board(juste, OBS, names=NAMES) if m.startswith("P1 (")]
    # côtés inconnus, aucune attribution possible (feuille 2–0) : dit
    assert [m for m in period_sheets_vs_board(P, OBS, names=NAMES) if m.startswith("P1 (")]


def test_fin_de_periode_lue_au_tableau_cause_impossible_retiree():
    end = {"period": 2, "clock": 0.0, "second": 179.9}
    msg = score_check({"A": 2, "B": 1}, {"left": 1, "right": 1, "second": 179.9}, source="feuille", a_side="left",
                      video_end=end, sheet_period_goals=P)["message"]
    assert ("Buts des feuilles de P1 à P2 : 2–1, alors que le tableau affichait 1–1 à la fin de P2 (chrono à 0:00) : à "
            "vérifier (feuille ou lecture du tableau).") in msg, msg
    assert "après la dernière lecture" not in msg
