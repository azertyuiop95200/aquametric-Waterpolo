"""P2-1498 : morceau absent de la vidéo SANS changement de score (fin de Q1 non filmée, 1–1 avant et après).

Avant : « égalité 8:00 (sur 10:00 de jeu filmé : vidéo arrêtée à P2 6:00, suite non filmée) » alors que 6:03 de ces
10:00 n'étaient pas filmées (temps en tête exact : score lu au tableau avant et après, mais pas « filmé »).
"""
from analytics import events as ev
from analytics.cli import filmed_gaps, generate_report

CSV = ("periode,chrono,equipe,joueur,type,issue\n"
       "1,7:20,A,5,tir,but\n1,6:30,B,7,tir,but\n2,7:10,A,9,tir,but\n")
END = {"period": 2, "clock": 360.0, "second": 239.8, "later_periods": [3, 4]}
GAP = {"kind": "period_junction", "period": 1, "clock_before": 360, "clock_after": 477, "period_length_s": 480,
       "score_before": [1, 1], "score_after": [1, 1]}


def test_morceau_sans_changement_de_score():
    rows, _ = ev.load_events(CSV)
    assert filmed_gaps([GAP], rows, 480) == []  # P2-1475 : rien à borner
    q = filmed_gaps([GAP], rows, 480, quiet=True)
    assert len(q) == 1 and q[0]["buts"] == 0 and q[0]["fin"] - q[0]["debut"] == 363
    assert filmed_gaps([{**GAP, "score_after": [2, 1]}], rows, 480, quiet=True) == []


def test_rapport_ne_dit_plus_jeu_filme():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta={"fin_video": END, "trous_video": [GAP]})
    assert not errors
    assert ("égalité 8:00 (sur 10:00 de jeu, dont 6:03 non filmées où le score lu au tableau n'a pas changé "
            "(P1 6:00 → P2 7:57) : vidéo arrêtée à P2 6:00, suite non filmée)") in html
    html2, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"trous_video": [GAP]})
    assert "de périodes codées, dont 6:03 non filmées où le score lu au tableau n'a pas changé" in html2
    plain, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"fin_video": END})
    assert "sur 10:00 de jeu filmé : vidéo arrêtée à P2 6:00" in plain


def test_avis_morceau_non_filme_p2_1501():
    html, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"fin_video": END, "trous_video": [GAP]})
    assert ('id="morceauxNonFilmes"' in html and "Morceau du match absent de la vidéo : P1 6:00 → P2 7:57 (6:03 de jeu)"
            " ; score inchangé au tableau avant et après, mais aucune action de ces moments n'est codée") in html
    # codage d'une autre source (action codée au milieu du morceau) : pas d'avis
    other = CSV + "1,3:00,B,4,tir,arret\n"
    html2, _ = generate_report(other, team_names=("Granville", "Lille"), meta={"trous_video": [GAP]})
    assert 'id="morceauxNonFilmes"' not in html2
    plain, _ = generate_report(CSV, team_names=("Granville", "Lille"))
    assert 'id="morceauxNonFilmes"' not in plain
