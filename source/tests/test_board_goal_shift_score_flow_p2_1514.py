"""P2-1514 : but codé au mauvais moment (même nombre de buts que le tableau) : le déroulé du score est calculé au chrono
codé sans réserve.

Piste du passage 564 : vidéo Q1 2:00 → 0:00 à bandeau, but de Granville à 1:30, de Lille à 0:40 ; le but de Lille codé à
1:10 (26 s de vidéo trop tôt). Pas de coupure P2-1509 (autant de buts codés que lus) : « temps de jeu en tête : Granville
0:20 » s'affichait sans dire que le tableau montrait l'égalisation 30 s plus tard.
"""
from analytics import events as ev
from analytics.cli import generate_report
from analytics.scoreboard_clock import board_goal_shifts


def _obs():
    out = []
    for s in range(0, 120, 4):
        a, b = (0, 0) if s < 30 else (1, 0) if s < 80 else (1, 1)
        out.append({"second": float(s), "period": 1, "clock_seconds": 120 - s, "home_score": a, "away_score": b,
                    "ocr_confidence": .9})
    return out


HEAD = "periode,chrono,equipe,joueur,type,issue\n"
SHIFTED = HEAD + "1,1:50,A,4,tir,arret\n1,1:30,A,4,tir,but\n1,1:10,B,7,tir,but\n1,0:20,A,5,tir,arret\n"
FULL = HEAD + "1,1:50,A,4,tir,arret\n1,1:30,A,4,tir,but\n1,0:40,B,7,tir,but\n1,0:20,A,5,tir,arret\n"
MISSING = HEAD + "1,1:50,A,4,tir,arret\n1,1:30,A,4,tir,but\n1,1:00,B,7,tir,hors_cadre\n1,0:20,A,5,tir,arret\n"


def test_but_code_trop_tot_signale_dans_le_deroule():
    rows, _ = ev.load_events(SHIFTED)
    shifts = board_goal_shifts(rows, _obs())
    assert len(shifts) == 1
    g = shifts[0]
    assert g["equipe"] == "B" and g["periode"] == 1 and g["chrono_code"] == 70
    assert g["avant"] == [1, 0] and g["apres"] == [1, 1] and 40 <= g["chrono_apres"] <= g["chrono_avant"] <= 44
    # le côté prouvé du bandeau (Granville à gauche) donne le même résultat
    assert board_goal_shifts(rows, _obs(), a_side="left") == shifts
    html, errors = generate_report(SHIFTED, team_names=("Granville", "Lille"), meta={"observations_tableau": _obs()})
    assert not errors
    assert ("chrono codé différent du tableau : but de Lille codé à P1 1:10, lu au tableau entre P1 0:44 et 0:40 "
            "(1–0 → 1–1, entre 76 s et 80 s de vidéo) — temps en tête, plus longue période sans marquer et buts de "
            "dernière minute calculés d'après le chrono codé, à vérifier") in html
    plain, _ = generate_report(SHIFTED, team_names=("Granville", "Lille"))
    assert "butsDecales" not in plain


def test_rien_si_codage_juste_but_absent_ou_equipe_inversee():
    for text in (FULL, MISSING):
        rows, _ = ev.load_events(text)
        assert board_goal_shifts(rows, _obs()) == []
        html, _ = generate_report(text, team_names=("Granville", "Lille"), meta={"observations_tableau": _obs()})
        assert "butsDecales" not in html
    rows, _ = ev.load_events(SHIFTED)
    # but de Lille codé au moment exact du but de Granville lu au tableau, rien d'autre : équipe à vérifier (P2-1387),
    # pas un chrono décalé
    wrong = HEAD + "1,1:50,A,4,tir,arret\n1,1:30,B,7,tir,but\n1,0:40,B,7,tir,but\n1,0:20,A,5,tir,arret\n"
    wrows, _ = ev.load_events(wrong)
    assert board_goal_shifts(wrows, _obs(), a_side="left") == []
    # lectures sans chrono : rien
    assert board_goal_shifts(rows, [dict(o, clock_seconds=None) for o in _obs()]) == []


def test_liste_des_buts_p2_1515():
    # P2-1515 : la ligne du but décalé dit le chrono lu au tableau ; l'autre but, juste, n'a rien
    html, _ = generate_report(SHIFTED, team_names=("Granville", "Lille"), meta={"observations_tableau": _obs()})
    assert ('<td>P1 01:10 <span class="sub butDecale">chrono codé ; but lu au tableau entre P1 0:44 et 0:40, à '
            'vérifier</span></td>') in html
    assert "<td>P1 01:30</td>" in html and html.count("butDecale\"") == 1
    full, _ = generate_report(FULL, team_names=("Granville", "Lille"), meta={"observations_tableau": _obs()})
    assert "butDecale" not in full


def test_instant_video_decale_mais_chrono_juste_rien():
    # timeline avec instants vidéo : but de Lille à 50 s de vidéo (au lieu de 76–80 s) mais chrono codé 0:42, juste :
    # le déroulé (calculé au chrono) n'est pas faux, rien n'est dit ici (P2-1385 / P2-1386 signalent l'instant vidéo)
    text = ("periode,chrono,equipe,joueur,type,issue,video_s\n1,1:50,A,4,tir,arret,10\n1,1:30,A,4,tir,but,30\n"
            "1,0:42,B,7,tir,but,50\n1,0:20,A,5,tir,arret,100\n")
    rows, _ = ev.load_events(text)
    assert board_goal_shifts(rows, _obs()) == []
    # même instant vidéo, chrono codé faux (1:10) : signalé
    rows, _ = ev.load_events(text.replace("1,0:42,B", "1,1:10,B"))
    assert [g["chrono_code"] for g in board_goal_shifts(rows, _obs())] == [70]
