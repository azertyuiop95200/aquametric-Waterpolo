"""P2-2040 (sonde 644 : `sonde_youtube_capture.py --parties 2 --lille-saut --xml --feuilles juste --vitesse 1`) : deux captures
YouTube, Q1 lue jusqu'à 0:00 (1–0) puis Q2 lue dès 1:30 déjà à 1–1 (début de Q2 non filmé, but de Lille dedans). La
timeline importée code ce but de Lille à P2 0:50, APRÈS le morceau. La page Statistiques disait « 1 but marqué pendant un
morceau absent de la vidéo (début de P2 → P2 1:30) et absent du codage, score codé faux ensuite » alors que le score codé
(1–1) est exactement le dernier score lu au tableau : le but est codé, seulement trop tard. Un but vraiment absent du
codage garde l'ancien message."""
from analytics.cli import cut_goal_coded_later, generate_report


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9}


OBS = ([_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 90, 4)] + [_obs(89.8, 1, 0, 1, 0)]
       + [_obs(s, 2, 90 - (s - 90), 1, 1) for s in range(90, 180, 4)])
HEAD = "periode,chrono,equipe,joueur,type,issue\n1,1:00,A,4,tir,but\n"
META = {"observations_tableau": OBS, "cote_equipe_a": "left"}


def test_goal_coded_after_the_hole_is_not_absent():
    html, errors = generate_report(HEAD + "2,0:50,B,9,tir,but\n", team_names=("Granville", "Lille"), meta=dict(META))
    assert not errors
    assert "absent du codage" not in html
    assert ("1 but marqué pendant un morceau absent de la vidéo (début de P2 → P2 1:30), d'après le tableau, et codé "
            "seulement après (but de Lille codé P2 0:50 : chrono codé à vérifier), score codé faux de ce morceau à ce but") in html
    assert "(score codé faux ensuite, jusqu'au but de Lille codé P2 0:50)" in html
    assert 'id="butCodeApresMorceau"' in html and "le score codé correspond au dernier score lu au tableau" in html
    assert 'class="sub butCodeTard"' in html
    assert "score codé, à vérifier" not in html  # le score 1–1 de ce but est juste


def test_goal_really_absent_keeps_message():
    html, _ = generate_report(HEAD + "2,0:40,A,4,tir,arret\n", team_names=("Granville", "Lille"), meta=dict(META))
    assert "et absent du codage, score codé faux ensuite" in html
    assert 'id="butCodeApresMorceau"' not in html


def test_total_above_board_is_not_explained():
    rows_csv = HEAD + "2,0:50,B,9,tir,but\n2,0:20,B,9,tir,but\n"  # 1–2 codé, 1–1 lu : rien n'est deviné
    html, _ = generate_report(rows_csv, team_names=("Granville", "Lille"), meta=dict(META))
    assert 'id="butCodeApresMorceau"' not in html and "codé seulement après" not in html


def test_side_unknown_requires_unambiguous_team():
    cut = {"debut": 480.0, "fin": 480.0 + 390, "buts": 1}
    hole = {"kind": "period_start", "period": 1, "clock_after": 90, "score_before": [1, 0], "score_after": [1, 1],
            "assumed_length": 480}
    rows = [{"periode": 1, "chrono": 60, "equipe": "A"}, {"periode": 2, "chrono": 50, "equipe": "B"}]
    tl = [{"t": 420.0, "equipe": "A", "periode": 1, "chrono": 60}, {"t": 910.0, "equipe": "B", "periode": 2, "chrono": 50}]
    assert cut_goal_coded_later(cut, [hole], rows, tl, OBS, "left", 480) == [
        {"equipe": "B", "periode": 2, "chrono": 50, "t": 910.0}]
    # 1–1 lu et codé : sans côté prouvé, l'équipe du but du morceau est ambiguë
    assert cut_goal_coded_later(cut, [hole], rows, tl, OBS, None, 480) is None
