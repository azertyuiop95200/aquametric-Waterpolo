"""P2-2084 (sonde 648 `sonde_deux_fichiers.py --duree 7:00 --q2-start 420 --q2-fige 20 --lille-goal-unfilmed --tableaux
mt-ecart`) : Q1.mp4 jusqu'à Q1 0:00 (1–0), Q2.mp4 ouvert à Q2 7:00 (chrono PLEIN, périodes de 7:00) déjà à 1–1 : le but de
Lille est lu entre la fin de Q1 et l'engagement de Q2 (aucun jeu entre les deux), absent du codage. Le contrôle disait « but
oublié au codage », mais le déroulé comptait « Granville 2:10 … sur 2:40 de jeu filmé » (pas de coupure : lectures de deux
périodes). Coupure à la fin de Q1 ; Q2 ouverte en cours de période (jeu non filmé possible) : pas de coupure (inchangé)."""
from analytics import events as ev
from analytics.scoreboard_clock import board_goal_cut


def _obs(q2_start):
    out = [{"second": float(s), "period": 1, "clock_seconds": 90 - s, "home_score": 1 if s >= 32 else 0, "away_score": 0,
            "ocr_confidence": .9} for s in range(0, 90, 4)]
    out.append({"second": 89.9, "period": 1, "clock_seconds": 0, "home_score": 1, "away_score": 0, "ocr_confidence": .9})
    out += [{"second": float(s), "period": 2, "clock_seconds": q2_start - max(0, s - 113), "home_score": 1,
             "away_score": 1, "ocr_confidence": .9} for s in range(93, 180, 4)]
    return out


CSV = "periode,chrono,equipe,joueur,type,issue\n1,1:00,A,4,tir,but\n2,6:10,A,7,tir,but\n"


def test_cut_at_end_of_q1_when_q2_opens_full():
    rows, _ = ev.load_events(CSV, period_s=420)
    cut = board_goal_cut(rows, _obs(420), period_s=420)
    assert cut is not None and cut["periode"] == 1 and cut["chrono_avant"] == 0
    assert cut["debut"] == ev.elapsed(1, 0, 420) and cut["tableau"]["avant"] == [1, 0] and cut["tableau"]["apres"] == [1, 1]


def test_no_cut_when_q2_opens_mid_period():
    rows, _ = ev.load_events(CSV, period_s=420)
    assert board_goal_cut(rows, _obs(360), period_s=420) is None


def test_cut_when_q2_already_running_but_no_jump():
    # Q2 lue à 7:56 3,2 s après Q1 0:00 (le chrono a couru depuis l'engagement, filmé) : rien de non filmé entre les deux
    obs = [o for o in _obs(480) if o["period"] == 1]
    obs += [{"second": float(s), "period": 2, "clock_seconds": 480 - round(s - 89.1), "home_score": 1, "away_score": 1,
             "ocr_confidence": .9} for s in range(93, 180, 4)]
    rows, _ = ev.load_events(CSV.replace("6:10", "6:50"))
    cut = board_goal_cut(rows, obs)
    assert cut is not None and cut["periode"] == 1 and cut["tableau"]["apres"] == [1, 1]
