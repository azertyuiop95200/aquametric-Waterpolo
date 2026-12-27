"""P2-1509 : but lu au tableau (filmé), absent du codage : le déroulé du score codé est faux ensuite.

Sonde du passage 564 (capture d'un lien, vidéo Q1 2:00 → 0:00, but de Granville à 1:30, de Lille à 0:40, fichier de
stats sans le but de Lille) : « temps de jeu en tête : Granville 1:30 » comptait comme menées les 40 s qui suivent
l'égalisation de Lille vue au tableau ; seul l'écart du score final le signalait, plus haut.
"""
from analytics.cli import generate_report
from analytics.scoreboard_clock import board_goal_cut
from analytics import events as ev


def _obs():
    out = []
    for s in range(0, 120, 4):
        a, b = (0, 0) if s < 30 else (1, 0) if s < 80 else (1, 1)
        out.append({"second": float(s), "period": 1, "clock_seconds": 120 - s, "home_score": a, "away_score": b,
                    "ocr_confidence": .9})
    return out


HEAD = "periode,chrono,equipe,joueur,type,issue\n"
MISSING = HEAD + "1,1:50,A,4,tir,arret\n1,1:30,A,4,tir,but\n1,1:00,B,7,tir,hors_cadre\n1,0:20,A,5,tir,arret\n"
FULL = HEAD + "1,1:50,A,4,tir,arret\n1,1:30,A,4,tir,but\n1,0:40,B,7,tir,but\n1,0:20,A,5,tir,arret\n"
LATE = HEAD + "1,1:50,A,4,tir,arret\n1,1:30,A,4,tir,but\n1,1:00,B,7,tir,but\n1,0:20,A,5,tir,arret\n"


def test_coupure_au_but_lu_absent_du_codage():
    rows, _ = ev.load_events(MISSING)
    cut = board_goal_cut(rows, _obs())
    assert cut is not None and cut["periode"] == 1 and cut["buts"] == 1
    assert cut["tableau"]["avant"] == [1, 0] and cut["tableau"]["apres"] == [1, 1]
    assert 76 <= cut["tableau"]["debut_s"] < cut["tableau"]["fin_s"] <= 84
    assert 40 <= cut["chrono_avant"] <= 44 and cut["debut"] == ev.elapsed(1, cut["chrono_avant"])
    html, errors = generate_report(MISSING, team_names=("Granville", "Lille"), meta={"observations_tableau": _obs()})
    assert not errors
    assert "but lu au tableau (1–0 → 1–1, entre 76 s et 80 s de vidéo) absent du codage à ce moment, score codé faux " \
           "ensuite" in html
    # Granville mène de P1 1:30 jusqu'à la dernière lecture avant le but de Lille (P1 0:44), pas jusqu'à la fin
    assert "temps de jeu en tête : Granville 0:46, Lille 0:00, égalité 6:30 (sur 7:16 de périodes codées : mesuré " \
           "jusqu'à P1 0:44" in html
    assert "buts dans la dernière minute d'une période non mesurés (but lu au tableau absent du codage)" in html
    plain, _ = generate_report(MISSING, team_names=("Granville", "Lille"))
    assert "absent du codage" not in plain and "Granville 1:30, Lille 0:00, égalité 6:30" in plain


def test_codage_juste_ou_but_au_mauvais_chrono_sans_coupure():
    for text in (FULL, LATE):  # LATE : but de Lille codé à 1:00 (50 s de vidéo, loin du tableau) : même nombre de buts
        rows, _ = ev.load_events(text)
        assert board_goal_cut(rows, _obs()) is None
        html, _ = generate_report(text, team_names=("Granville", "Lille"), meta={"observations_tableau": _obs()})
        assert "absent du codage" not in html
    rows, _ = ev.load_events(MISSING)
    assert board_goal_cut(rows, []) is None
    # lectures sans chrono : rien de sûr, pas de coupure
    assert board_goal_cut(rows, [dict(o, clock_seconds=None) for o in _obs()]) is None


def test_but_code_non_situe_au_tableau_pas_de_coupure():
    # but de Lille codé à P1 0:30 (≈ 90 s de vidéo) quand le chrono n'est pas lu (84–100 s, score lu) : impossible de le
    # situer ; il peut être le but lu au tableau à 76–80 s → aucune coupure affirmée
    obs = [dict(o, clock_seconds=None) if 84 <= o["second"] <= 100 else o for o in _obs()]
    text = HEAD + "1,1:50,A,4,tir,arret\n1,1:30,A,4,tir,but\n1,0:30,B,7,tir,but\n1,0:10,A,5,tir,arret\n"
    rows, _ = ev.load_events(text)
    assert board_goal_cut(rows, obs) is None
    # même codage sans ce but : coupure
    rows, _ = ev.load_events(text.replace("1,0:30,B,7,tir,but\n", ""))
    assert board_goal_cut(rows, obs) is not None
