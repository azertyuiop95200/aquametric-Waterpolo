"""P2-2050 (sonde 645 : `sonde_deux_fichiers.py --duree 7:00 --q2-start 360 --q2-fige 20 --lille-goal-unfilmed --tableaux ecart
--feuilles ecart`) : Granville marque en P1 et en P2 (codés), Lille marque au début de P2 non filmé (lu au tableau 1–0 → 1–1,
absent du codage). Le déroulé disait « plus longue série de buts sans réponse : Granville 1 » (séries comptées jusqu'au
morceau, P2-1511), les points clés « plus longue série : 2 buts consécutifs » par-dessus le but non codé de Lille."""
from analytics.cli import generate_report


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9}


OBS = ([_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 90, 4)] + [_obs(89.8, 1, 0, 1, 0)]
       + [_obs(s, 2, 90 - (s - 90), 1, 1) for s in range(90, 130, 4)]
       + [_obs(s, 2, 90 - (s - 90), 2, 1) for s in range(130, 180, 4)])
META = {"observations_tableau": OBS, "cote_equipe_a": "left"}
CSV = "periode,chrono,equipe,joueur,type,issue\n1,1:00,A,4,tir,but\n2,0:40,A,7,tir,but\n"


def test_key_points_series_stop_at_the_uncoded_goal():
    html, errors = generate_report(CSV, team_names=("Granville", "Lille"), meta=dict(META))
    assert not errors
    assert "absent du codage, score codé faux ensuite" in html  # coupure P2-1474 bien en place
    assert "plus longue série de buts sans réponse : Granville 1" in html
    assert "2 buts consécutifs" not in html
    assert ("jamais deux buts de suite sans réponse adverse (séries comptées jusqu'au début de P2 : score codé faux "
            "ensuite)") in html


def test_without_unfilmed_goal_series_unchanged():
    obs = ([_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 90, 4)] + [_obs(89.8, 1, 0, 1, 0)]
           + [_obs(s, 2, 90 - (s - 90), 1 if s < 130 else 2, 0) for s in range(90, 180, 4)])
    html, _ = generate_report(CSV, team_names=("Granville", "Lille"), meta={"observations_tableau": obs, "cote_equipe_a": "left"})
    assert "plus longue série : 2 buts consécutifs." in html
    assert "séries comptées" not in html


def test_key_points_series_until_the_goal_coded_later_p3_2602():
    """P3-2602 (sonde 700) : but de Lille du morceau non filmé codé plus tard (P2-2040) : le déroulé dit « jusqu'au but de
    Lille codé P2 0:10 », les points clés disaient seulement « score codé faux ensuite » (jusqu'à la fin ?)."""
    late = CSV + "2,0:10,B,9,tir,but\n"
    html, errors = generate_report(late, team_names=("Granville", "Lille"), meta=dict(META))
    assert not errors
    assert "jusqu'au but de Lille codé P2 0:10" in html.split('id="derouleScore"')[1].split("</p>")[0]
    assert ("(séries comptées jusqu'au début de P2 : score codé faux ensuite, jusqu'au but de Lille codé P2 0:10)"
            in html), html.split('id="pointsCles"')[1][:3000] if 'id="pointsCles"' in html else ""
