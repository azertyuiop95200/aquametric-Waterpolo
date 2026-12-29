"""P2-1930 (sonde du passage 633 : `sonde_youtube_capture.py --debut 465 --vitesse 1 --xml --xml-decalage 30`) : timeline
codée sur un autre fichier, instants vidéo décalés de 30 s : le but de Lille (chrono codé P1 0:30, lu au tableau vers 524 s
où le score passe à 1–1) est codé à 495 s, où le tableau montre le but de Granville. La page disait « équipe du but à
vérifier » (faux indice : l'équipe est juste, c'est l'instant qui est décalé) et « période, chrono ou instant vidéo à
vérifier » sans repère. Désormais : pas d'indice d'équipe, et les deux changements de score sont cités."""
from analytics.scoreboard_clock import coded_goal_team_mismatch, coding_vs_board, usable_readings

NAMES = {"A": "Granville", "B": "Lille"}


def _obs(second, clock, left, right):
    return {"second": float(second), "period": 1, "clock_seconds": float(clock), "home_score": left, "away_score": right,
            "ocr_confidence": 0.9}


# lecture toutes les ~3 s, Q1 1:30 → 0:00 de 465 à 555 s ; but de Granville vers 495 s, de Lille vers 525 s
OBS = [_obs(465 + t, 90 - t, 1 if t >= 31 else 0, 1 if t >= 60 else 0) for t in range(0, 91, 3)]


def _goal(team, video, clock):
    return {"type": "tir", "issue": "but", "equipe": team, "periode": 1, "chrono": clock, "video_s": video}


def test_pas_d_indice_d_equipe_quand_le_chrono_tombe_sur_le_but_de_la_bonne_equipe():
    goals = [_goal("A", 465, 60), _goal("B", 495, 30)]
    assert coded_goal_team_mismatch(goals, OBS, "left", NAMES) == []


def test_indice_d_equipe_garde_si_le_chrono_tombe_aussi_sur_le_but_de_l_autre_equipe():
    # Lille codée à 495 s avec le chrono du but de Granville (P1 1:00) : c'est bien l'équipe qui est en cause
    msgs = coded_goal_team_mismatch([_goal("B", 495, 60)], OBS, "left", NAMES)
    assert len(msgs) == 1 and "équipe du but à vérifier" in msgs[0], msgs


def test_contrôle_du_chrono_cite_les_deux_changements():
    msgs = coding_vs_board([_goal("B", 495, 30)], usable_readings(OBS), NAMES, observations=OBS)
    assert len(msgs) == 1, msgs
    m = msgs[0]
    assert "instant vidéo ou chrono codé à vérifier (à cet instant vidéo, le score lu passe de 0–0 à 1–0 ; " in m, m
    assert "le chrono codé P1 0:30 est lu au tableau vers" in m and "où il passe de 1–0 à 1–1)" in m, m
