"""P2-1475 : but marqué pendant une FIN (ou un DÉBUT) de période absente de la vidéo.

Sonde (passage 550) : fichier Q1.mp4 arrêté à Q1 3:00 (1–0), fichier Q2.mp4 commencé à Q2 8:00 (1–1) : le but de Lille
est marqué pendant les 3 dernières minutes de Q1, non filmées (morceau « period_end », P2-1260). P2-1474 ne traitait que
les morceaux À L'INTÉRIEUR d'une période : temps en tête compté « Granville en tête » à travers la fin de Q1 (but codé à
un instant inventé), ou jusqu'au bout si le but n'est pas codé (score codé faux ensuite) ; rien n'était dit.
"""
from analytics import events as ev
from analytics.cli import filmed_gaps, generate_report

END = {"kind": "period_end", "period": 1, "clock_before": 180.0, "clock_after": None, "period_length_s": None,
       "video_elapsed_s": 2.0, "missing_play_s": 178.0, "second_before": 300.0, "second_after": 302.0,
       "score_before": [1, 0], "score_after": [1, 1]}
START = {"kind": "period_start", "period": 1, "clock_before": None, "clock_after": 330.0, "period_length_s": 480,
         "video_elapsed_s": 2.0, "missing_play_s": 148.0, "second_before": 470.0, "second_after": 472.0,
         "score_before": [1, 0], "score_after": [1, 1]}
JUNCTION = dict(END, kind="period_junction", clock_after=330.0, period_length_s=480, missing_play_s=328.0)
# Granville but Q1 6:00 (120 s) ; Lille but Q1 1:00 (420 s, dans la fin de Q1 non filmée, d'après la feuille) ;
# Granville but Q3 5:00 (1 140 s).
CSV = ("periode,chrono,equipe,joueur,type,issue\n"
       "1,6:00,A,4,tir,but\n1,1:00,B,7,tir,but\n2,6:00,A,4,tir,arret\n3,5:00,A,4,tir,but\n4,1:00,B,9,tir,arret\n")
CSV_MISSING = ("periode,chrono,equipe,joueur,type,issue\n"
               "1,6:00,A,4,tir,but\n2,6:00,A,4,tir,arret\n3,5:00,A,4,tir,but\n4,1:00,B,9,tir,arret\n")


def test_morceaux_de_bord_de_periode():
    rows, _ = ev.load_events(CSV)
    assert filmed_gaps([END], rows, ev.PERIOD_S) == [
        {"debut": 300, "fin": 480, "buts": 1, "periode": 1, "chrono_avant": 180.0, "chrono_apres": None, "non_filme_min": 178.0,
         "periode_apres": 2}]  # P3-1980 : borne basse gardée
    assert filmed_gaps([START], rows, ev.PERIOD_S)[0]["debut"] == 480
    assert filmed_gaps([START], rows, ev.PERIOD_S)[0]["fin"] == 630
    assert [(g["debut"], g["fin"]) for g in filmed_gaps([JUNCTION], rows, ev.PERIOD_S)] == [(300, 630)]
    assert filmed_gaps([dict(END, score_after=[1, 0])], rows, ev.PERIOD_S) == []     # score inchangé
    assert filmed_gaps([dict(END, period=6)], rows, ev.PERIOD_S) == []                # période non codée


def test_but_code_dans_la_fin_de_periode_non_filmee():
    rows, _ = ev.load_events(CSV)
    S = ev.compute(rows)
    assert S["deroule_score"]["temps"]["A"] == 1080          # avant : 120 → 420 compté en tête de Granville
    d = ev.score_flow(S["timeline"], S["bornes_periodes"], unfilmed=filmed_gaps([END], rows, ev.PERIOD_S))
    # Granville mène 120 → 300 puis 1140 → 1920 ; égalité 0 → 120 et 480 → 1140 ; 300 → 480 non filmé.
    assert d["temps"] == {"A": 960, "B": 0, "egalite": 780, "total": 1740, "non_filme": 180}
    assert d["derniere_minute"] is None
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"trous_video": [END]})
    assert not errors
    assert "hors 3:00 de jeu au chrono, dont au moins 2:58 non filmées, où le score a changé (P1 3:00 → fin de P1)" in html
    html, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"trous_video": [JUNCTION]})
    assert "hors 5:30 de jeu au chrono, dont au moins 5:28 non filmées, où le score a changé (P1 3:00 → P2 5:30)" in html   # fin de Q1 + début de Q2
    html, _ = generate_report(CSV.replace("1,1:00,B,7", "2,7:00,B,7"), team_names=("Granville", "Lille"),
                              meta={"trous_video": [START]})
    assert "(début de P2 → P2 5:30)" in html


def test_but_non_filme_absent_du_codage():
    rows, _ = ev.load_events(CSV_MISSING)
    S = ev.compute(rows)
    d = ev.score_flow(S["timeline"], S["bornes_periodes"], unfilmed=filmed_gaps([END], rows, ev.PERIOD_S))
    assert d["temps"] == {"A": 180, "B": 0, "egalite": 120, "total": 300}             # mesuré jusqu'à Q1 3:00
    html, _ = generate_report(CSV_MISSING, team_names=("Granville", "Lille"), meta={"trous_video": [END]})
    assert ("mesuré jusqu'à P1 3:00 : 1 but marqué pendant un morceau absent de la vidéo (P1 3:00 → fin de P1) et absent "
            "du codage, score codé faux ensuite") in html


def test_diagnostic_donne_le_score_autour_de_la_fin_de_periode():
    from services.autonomous_engine import period_end_gaps
    obs = []
    for s in range(0, 60, 10):        # Q1 4:00 → 3:10, 1–0
        obs.append({"second": float(s), "period": 1, "clock_seconds": 240 - s, "home_score": 1, "away_score": 0,
                    "ocr_confidence": .9})
    for s in range(60, 120, 10):      # Q2 8:00 → , 1–1
        obs.append({"second": float(s), "period": 2, "clock_seconds": 480 - (s - 60), "home_score": 1, "away_score": 1,
                    "ocr_confidence": .9})
    gaps = period_end_gaps(obs)
    assert len(gaps) == 1 and gaps[0]["kind"] == "period_end"
    assert gaps[0]["score_before"] == [1, 0] and gaps[0]["score_after"] == [1, 1]
