"""P2-1537 / P2-1538 : codage poursuivi après l'arrêt de la vidéo (partie Q3 codée jusqu'à Q3 6:30, vidéo arrêtée à
Q3 7:00) et but filmé OUBLIÉ au codage (sonde du passage 576, ``--q3-oubli``). Avant : aucune coupure du déroulé (le but
lu tombait après le dernier instant vidéo codé, donc « hors de la partie couverte par le codage », et le but de l'autre
équipe codé après la vidéo, non situable, bloquait tout) ; le contrôle du score disait seulement « des buts manquent »."""
from analytics import events as ev
from analytics.app_bridge import coded_score_at_video_end, score_check
from analytics.cli import generate_report
from analytics.scoreboard_clock import board_goal_cut


def _obs():
    out = []
    for s in range(0, 101, 4):  # P1 2:00 → 0:20, Granville (à gauche) marque à 30 s et à 70 s ; vidéo arrêtée à 100 s
        a = 0 if s < 30 else 1 if s < 70 else 2
        out.append({"second": float(s), "period": 1, "clock_seconds": 120 - s, "home_score": a, "away_score": 0,
                    "ocr_confidence": .9})
    return out


CSV = ("periode,chrono,equipe,joueur,type,issue,video_s\n"
       "1,1:30,A,4,tir,but,30\n1,0:05,B,9,tir,but,\n")   # 2e but de Granville (P1 0:50) oublié ; Lille après la vidéo


def test_coupure_quand_le_codage_continue_apres_la_video():
    rows, _ = ev.load_events(CSV)
    cut = board_goal_cut(rows, _obs(), a_side="left")
    assert cut is not None and cut["tableau"]["equipe"] == "A" and cut["tableau"]["apres"] == [2, 0]
    assert cut["periode"] == 1 and 48 <= cut["chrono_avant"] <= 52
    # côté du bandeau non prouvé : le but de Lille non situé peut être celui-ci, rien d'affirmé (inchangé)
    assert board_goal_cut(rows, _obs()) is None
    # codage arrêté avec la vidéo (pas de but de Lille ensuite) : but lu hors de la partie codée, inchangé
    rows2, _ = ev.load_events(CSV.split("1,0:05")[0])
    assert board_goal_cut(rows2, _obs(), a_side="left") is None


def test_deroule_coupe_sans_temps_apres_la_video():
    meta = {"observations_tableau": _obs(), "cote_equipe_a": "left",
            "fin_video": {"period": 1, "clock": 20.0, "second": 100.0, "later_periods": [2, 3, 4]}}
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta=meta)
    assert not errors
    flow = html.split('id="derouleScore"')[1].split("</p>")[0]
    assert "but de Granville lu au tableau (1–0 → 2–0" in flow and "absent du codage à ce moment" in flow
    assert "codées ensuite, non filmées" not in flow            # coupure avant l'arrêt de la vidéo : temps non compté
    assert 'id="codageApresVideo"' in html


def test_controle_du_score_a_la_fin_de_la_video():
    rows, _ = ev.load_events(CSV)
    end = coded_score_at_video_end(rows, {"period": 1, "clock": 20, "second": 100})
    assert (end["A"], end["B"], end["after"]) == (1, 0, 1)
    check = score_check({"A": 1, "B": 1}, {"left": 2, "right": 0, "second": 100}, end_score=end, a_side="left")
    assert check["status"] == "ecart"
    assert ("le codage donnait 1–0, alors que le tableau affichait 2–0 : à vérifier (chrono ou équipe d'un but codé, ou "
            "lecture du tableau) ; le but codé après ce moment n'a pas été filmé et n'explique pas cet écart.") in check["message"]
    plain = score_check({"A": 1, "B": 1}, {"left": 2, "right": 0, "second": 100}, a_side="left")
    assert "À la fin de la vidéo" not in plain["message"]


def test_but_lu_signale_quand_le_codage_continue_apres_la_video():
    # P2-1539 : contrôle P2-1386 « but lu au tableau sans but codé » : même partie couverte par le codage
    from analytics.scoreboard_clock import board_goals_without_coded_goal
    rows, _ = ev.load_events(CSV)
    found = board_goals_without_coded_goal(rows, _obs())
    assert len(found) == 1 and found[0][2:] == ((1, 0), (2, 0)) and 66 <= found[0][0] < found[0][1] <= 74
    rows2, _ = ev.load_events(CSV.split("1,0:05")[0])             # codage arrêté avec la vidéo : rien (inchangé)
    assert board_goals_without_coded_goal(rows2, _obs()) == []
    rows3, _ = ev.load_events(CSV.replace("1,0:05", "1,0:40"))     # action non située 10 s de jeu après : trop près
    assert board_goals_without_coded_goal(rows3, _obs()) == []
