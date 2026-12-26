"""P2-1468 : codage d'une vidéo arrêtée en cours de période (dernière lecture du tableau Q1 5:30).

Avant : « temps de jeu en tête … égalité 7:00 (sur 8:00 de périodes codées) » et « plus longue période sans marquer »
comptaient la fin de Q1, jamais filmée (score inconnu), comme du temps à égalité / sans but. Désormais ces mesures
s'arrêtent à la fin de la vidéo, les buts de la dernière minute ne sont pas mesurés et l'arrêt est dit sous le score.
"""
from analytics import events as ev
from analytics.cli import filmed_end, generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
       "1,7:21,A,4,tir,but,38\n1,7:00,B,7,tir,arret,60\n1,6:21,B,9,tir,but,98\n")
END = {"period": 1, "clock": 330.0, "second": 149.8, "later_periods": [2, 3, 4]}


def test_score_flow_borne_a_la_fin_filmee():
    rows, _ = ev.load_events(CSV)
    S = ev.compute(rows)
    full = S["deroule_score"]
    assert full["temps"]["egalite"] == 420 and full["fin_filmee"] is None  # comportement inchangé sans borne
    d = ev.score_flow(S["timeline"], S["bornes_periodes"], filmed_end=150)
    assert d["temps"] == {"A": 60, "B": 0, "egalite": 90, "total": 150}
    assert d["disette_max"] == {"A": 111, "B": 99}
    assert d["derniere_minute"] is None and d["fin_filmee"] == 150


def test_fin_video_ignoree_si_le_codage_va_plus_loin():
    rows, _ = ev.load_events(CSV + "2,7:00,A,4,tir,arret,\n")
    assert filmed_end(END, rows, ev.PERIOD_S) is None           # période codée après la fin de la vidéo
    rows, _ = ev.load_events(CSV + "1,4:00,A,4,tir,arret,\n")
    assert filmed_end(END, rows, ev.PERIOD_S) is None           # action codée 1:30 après la dernière lecture
    rows, _ = ev.load_events(CSV)
    assert filmed_end({**END, "clock": 0}, rows, ev.PERIOD_S) is None  # période filmée jusqu'au bout
    assert filmed_end({"period": 1, "clock": None}, rows, ev.PERIOD_S) is None
    assert filmed_end(END, rows, ev.PERIOD_S) == 150


def test_rapport_dit_la_fin_de_la_video():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"fin_video": END})
    assert not errors
    assert 'id="finVideo"' in html and "Vidéo arrêtée à P1 5:30" in html and "fin de P1 et P2, P3, P4 non filmées" in html
    assert "égalité 1:30 (sur 2:30 de jeu filmé : vidéo arrêtée à P1 5:30, suite non filmée)" in html
    assert "Granville 1:51, Lille 1:39" in html
    assert "dernière minute d'une période non mesurés" in html
    plain, _ = generate_report(CSV, team_names=("Granville", "Lille"))
    assert 'id="finVideo"' not in plain and "égalité 7:00 (sur 8:00 de périodes codées)" in plain


# P2-1469 : vidéo commencée en cours de période (première lecture Q1 5:30, encore 0–0).
CSV_START = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
             "1,5:00,A,4,tir,but,30\n1,3:00,B,9,tir,but,150\n")
START = {"period": 1, "clock": 330.0, "second": 0.0, "missing_play_s": 150.0, "period_length_s": 480}


def test_score_flow_borne_au_debut_filme():
    from analytics.cli import filmed_start
    rows, _ = ev.load_events(CSV_START)
    assert filmed_start(START, rows, ev.PERIOD_S) == 150
    rows2, _ = ev.load_events(CSV_START + "1,7:00,A,4,tir,arret,\n")
    assert filmed_start(START, rows2, ev.PERIOD_S) is None      # action codée avant le début de la vidéo
    S = ev.compute(rows)
    d = ev.score_flow(S["timeline"], S["bornes_periodes"], filmed_start=150)
    assert d["temps"] == {"A": 120, "B": 0, "egalite": 210, "total": 330} and d["debut_filme"] == 150
    assert d["disette_max"] == {"A": 300, "B": 180}
    html, errors = generate_report(CSV_START, team_names=("Granville", "Lille"), meta={"debut_video": START})
    assert not errors and 'id="debutVideo"' in html and "Vidéo commencée à P1 5:30" in html
    assert "égalité 3:30 (sur 5:30 de jeu filmé : vidéo commencée à P1 5:30)" in html


def test_diagnostic_debut_de_periode_non_filme():
    from services.analysis_diagnostics import video_start_in_period
    obs = [{"second": float(s), "period": 1, "clock_seconds": 330 - s, "home_score": 0, "away_score": 0,
            "ocr_confidence": .9, "score_state_confirmed": True} for s in range(0, 120, 10)]
    got = video_start_in_period(obs, 480)
    assert got and got["period"] == 1 and got["clock"] == 330 and got["missing_play_s"] == 150
    assert video_start_in_period(obs, None) is None                       # durée de période non réglée : rien
    full = [dict(o, clock_seconds=480 - o["second"]) for o in obs]
    assert video_start_in_period(full, 480) is None                       # période filmée dès 8:00
    late = [dict(o, clock_seconds=470 - o["second"]) for o in obs]
    assert video_start_in_period(late, 480) is None                       # 10 s : sous la tolérance
