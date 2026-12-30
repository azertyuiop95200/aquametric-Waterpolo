"""P2-2122 / P3-2121 (sonde 652 `sonde_youtube_capture.py --duree 7 --parties 2 --lille-saut --xml --feuilles ecart
--recapture courte-apres --vitesse 1`) : morceau absent « P1 1:02 → P2 1:30 » où le tableau passe de 0–0 à 1–1 ; le but de
Granville est codé DANS le morceau (P1 1:00), celui de Lille APRÈS (P2 0:50), score codé final 1–1 = dernier score lu.
Avant : déroulé « 2 buts marqués pendant un morceau absent de la vidéo … et absents du codage » (faux : les deux sont codés),
et l'écart de Granville sur la feuille de P1 attribué au morceau (« 2 buts ont pu y être marqués, sans pouvoir être codé »)
alors que le but de Granville du morceau est déjà codé."""
from analytics.app_bridge import unfilmed_goal_pieces
from analytics.box_score import _coded_period_unfilmed_pieces
from analytics.cli import generate_report


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9}


OBS = ([_obs(s, 1, 90 - s, 0, 0) for s in range(0, 29, 4)] + [_obs(28, 1, 62, 0, 0)]
       + [_obs(s, 2, 90 - (s - 30), 1, 1) for s in range(30, 120, 4)])
GAP = {"kind": "period_junction", "period": 1, "clock_before": 62, "clock_after": 90, "score_before": [0, 0],
       "score_after": [1, 1], "length_set": True}
META = {"observations_tableau": OBS, "cote_equipe_a": "left", "trous_video": [GAP], "duree_periode_reglee": True}
CSV = "periode,chrono,equipe,joueur,type,issue\n1,1:00,A,4,tir,but\n2,0:50,B,9,tir,but\n"


def test_goal_coded_inside_and_other_after_not_absent():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta=dict(META), period_s=420)
    assert not errors
    assert "absents du codage" not in html and "et absent du codage" not in html
    assert ("2 buts marqués pendant un morceau absent de la vidéo (P1 1:02 → P2 1:30), d'après le tableau, 1 codé dedans et "
            "1 codé seulement après (but de Lille codé P2 0:50 : chrono codé à vérifier)") in html


def test_other_goal_really_absent_keeps_message():
    html, _ = generate_report("periode,chrono,equipe,joueur,type,issue\n1,1:00,A,4,tir,but\n2,0:40,A,4,tir,arret\n",
                              team_names=("Granville", "Lille"), meta=dict(META), period_s=420)
    assert "et absents du codage, score codé faux ensuite" in html


def _goal(team, period, chrono):
    return {"type": "tir", "issue": "but", "equipe": team, "periode": period, "chrono": chrono}


def test_lacking_team_goal_coded_inside_piece_not_cited():
    pieces = unfilmed_goal_pieces({"unfilmed_gaps": [GAP]})
    events = [_goal("A", 1, 60), _goal("B", 2, 50)]
    assert _coded_period_unfilmed_pieces(pieces, 1, False, {"A"}, "left", events) == ""
    # écart de Lille : son but du morceau n'est pas codé dedans → cité, accord au pluriel
    got = _coded_period_unfilmed_pieces(pieces, 1, False, {"B"}, "left", events)
    assert "2 buts ont pu y être marqués, sans pouvoir être codés" in got
