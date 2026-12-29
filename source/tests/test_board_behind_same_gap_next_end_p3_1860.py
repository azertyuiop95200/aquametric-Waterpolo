"""P3-1860 (sonde du passage 626, `sonde_youtube_capture.py --parties 2 --tableaux ecart --avant-capture --sans-but-lille`) :
partie 1 arrêtée à Q1 0:40 (1–0), partie 2 lue de Q2 1:30 (1–0) à Q2 0:00 (1–1) ; tableau d'équipes P1 2–0, P2 0–1. L'écart
dit au début de P2 (P2-1721) était redit comme NOUVEL écart en fin de P2 (même écart de 1 but pour Granville), d'où
l'en-tête « tableau d'équipes différent … en fin de P1 et P2 » (avec des feuilles lues en fin de P1 : « en fin de P1 »)."""
from analytics.scoreboard_clock import period_sheets_vs_board

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, period, clock, left, right):
    return {"second": second, "period": period, "clock_seconds": clock, "home_score": left, "away_score": right,
            "ocr_confidence": 0.9}


OBS = ([_obs(t, 1, 90 - t, 0 if t < 30 else 1, 0) for t in range(0, 51, 7)]
       + [_obs(90 + t, 2, 90 - t, 1, 0 if t < 40 else 1) for t in range(0, 91, 7)] + [_obs(179.9, 2, 0, 1, 1)])
P = {1: {"A": 2, "B": 0}, 2: {"A": 0, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}


def test_meme_ecart_en_fin_de_p2_apres_ecart_au_debut_de_p2():
    for source in ("feuille", "tableau"):
        out = period_sheets_vs_board(P, OBS, a_side="left", names=NAMES, source=source)
        assert out[0].startswith("P1 (fin de période non lue au tableau)"), out
        assert out[1].startswith("Fin de P2 : même écart entre"), out
        assert len(out) == 2, out


def test_nouvel_ecart_en_p2_toujours_dit():
    autre = {**P, 2: {"A": 0, "B": 2}}  # Lille 2 buts en P2 sur la feuille, 1 au tableau : écart nouveau
    out = period_sheets_vs_board(autre, OBS, a_side="left", names=NAMES)
    assert out[1].startswith("Fin de P2 : feuilles de P1 à P2 Granville 2 – 2 Lille"), out


def test_tableau_deja_en_avance_au_debut_de_p2_pas_de_report():
    # Lille déjà à 1 au début de P2 (but de début de P2) : écart non retenu, la fin de P2 reste comparée en entier
    obs = OBS[:8] + [_obs(90 + t, 2, 90 - t, 1, 1) for t in range(0, 91, 7)] + [_obs(179.9, 2, 0, 1, 1)]
    out = period_sheets_vs_board(P, obs, a_side="left", names=NAMES)
    assert not any("même écart" in m for m in out), out
