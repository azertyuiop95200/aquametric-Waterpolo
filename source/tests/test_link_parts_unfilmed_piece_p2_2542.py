"""P2-2542 (sonde 694 : `sonde_youtube_capture.py --parties 2 --lille-saut --xml --xml-decalage 5 --feuilles ecart`) :
match YouTube en deux liens, début de P2 filmé par aucun des deux : « le but a pu être marqué pendant ce morceau absent de
la vidéo » — il n'y a pas une vidéo ; le morceau est absent des vidéos du match. Vidéo importée : inchangé."""
from analytics.cli import generate_report
from analytics.scoreboard_clock import coded_goals_vs_board, in_match_videos

from tests.test_link_switch_goal_checks_p2_2530 import NAMES, _goal, _obs


def _observations(parts):
    p1, p2 = (1, 2) if parts else (None, None)
    return ([_obs(s, 1, 90 - s, 0 if s < 31 else 1, 0, p1) for s in range(0, 50, 4)] + [_obs(49.8, 1, 40, 1, 0, p1)]
            + [_obs(s, 2, 90 - (s - 90), 1, 1, p2) for s in range(90, 181, 4)])


def test_check_says_absent_from_the_match_videos():
    goals = [_goal(30, "A", 1, 60), _goal(130, "B", 2, 50)]
    two = coded_goals_vs_board(goals, _observations(True), NAMES, period_s=420)
    one = coded_goals_vs_board(goals, _observations(False), NAMES, period_s=420)
    assert one and "absent de la vidéo" in one[0], one
    assert two and "absent de la vidéo" not in two[0] and "absent des vidéos du match" in two[0], two


def test_stats_report_says_absent_from_the_match_videos():
    from tests.test_goal_coded_in_unfilmed_piece_p2_1527 import _cut_q1
    csv = "video_s,periode,chrono,equipe,joueur,type,issue\n29,1,0:20,A,4,tir,but\n"

    def meta(obs):
        return {"debut_video": {"period": 1, "clock": 100, "second": 0.0},
                "fin_video": {"period": 2, "clock": 345, "second": 179.0, "later_periods": [3, 4]},
                "observations_tableau": obs,
                "trous_video": [{"kind": "period_junction", "period": 1, "clock_before": 58, "clock_after": 477,
                                 "period_length_s": 480, "second_before": 42.0, "second_after": 47.0,
                                 "score_before": [1, 0], "score_after": [1, 0]}]}
    parts = [dict(o, partie=1 if o["second"] < 45 else 2) for o in _cut_q1()]
    html, errors = generate_report(csv, team_names=("Granville", "Lille"), meta=meta(parts))
    plain, _ = generate_report(csv, team_names=("Granville", "Lille"), meta=meta(_cut_q1()))
    assert not errors
    assert "chrono codé dans un morceau absent de la vidéo (P1 0:58 → P2 7:57)" in plain
    assert ("chrono codé dans un morceau absent des vidéos du match (P1 0:58 → P2 7:57), alors qu'à l'instant vidéo "
            "codé le tableau montre ce but (0-0 → 1-0 entre 27,0 s et 30,0 s de la chronologie du match)") in html
    assert "absent de la vidéo" not in html


def test_helper_leaves_other_words():
    assert in_match_videos("la vidéo absente de la vidéothèque") == "la vidéo absente de la vidéothèque"
    assert in_match_videos("morceaux absents de la vidéo") == "morceaux absents des vidéos du match"


def test_diagnostic_message_p2_2543():
    """P2-2543 : diagnostic d'un match en deux liens : « Début de Q1 absent de la vidéo », « Début de Q2 absent de la
    vidéo » → « absent des vidéos du match » ; vidéo unique : inchangé."""
    from services.analysis_diagnostics import analysis_diagnostics
    from tests.test_link_parts_chronology_wording_p2_2520 import _auto
    msg = analysis_diagnostics(_auto(), [], team_names=("Granville", "Lille"))["message"]
    assert "Début de Q1 absent des vidéos du match : première lecture du tableau Q1 1:30" in msg, msg
    assert "Début de Q2 absent des vidéos du match : Q1 lue jusqu'à sa fin" in msg, msg
    assert "absent de la vidéo" not in msg
    plain = analysis_diagnostics(_auto(False), [], team_names=("Granville", "Lille"))["message"]
    assert "Début de Q1 absent de la vidéo : " in plain and "Début de Q2 absent de la vidéo : " in plain


def test_goals_reconciliation_p2_2544():
    """P2-2544 : but lu au tableau sans candidat, « entre 89,9 s et 90,0 s (… passage absent de la vidéo …) » d'un match
    en deux liens → chronologie du match, passage de la vidéo 1 à la vidéo 2, absent des vidéos du match."""
    from services.analysis_diagnostics import goals_reconciliation

    def o(s, p, c, h, a, part):
        d = {"second": float(s), "period": p, "clock_seconds": c, "home_score": h, "away_score": a,
             "ocr_confidence": .9, "roi_name": "top"}
        return dict(d, partie=part) if part else d

    def labels(parts):
        pa, pb = (1, 2) if parts else (None, None)
        obs = ([o(s, 1, 90 - s, 1 if s >= 32 else 0, 0, pa) for s in range(0, 90, 4)] + [o(89.9, 1, 0, 1, 0, pa)]
               + [o(s, 2, 180 - s, 1, 1, pb) for s in range(90, 180, 4)])
        r = goals_reconciliation(obs, [], {"left": 1, "right": 1, "second": 178.0},
                                 {"left": "Granville", "right": "Lille"})
        return [x["label"] for x in r["ranges"]]
    two = labels(True)
    assert two[0] == "Granville : but n° 1, entre 28,0 s et 32,0 s de la chronologie du match"
    assert two[1].startswith("Lille : but n° 1, entre 89,9 s et 90,0 s de la chronologie du match, au passage de la "
                             "vidéo 1 à la vidéo 2 (lien suivant du match) (lu en Q1 puis en Q2"), two[1]
    assert "passage absent des vidéos du match" in two[1]
    one = labels(False)
    assert one[0] == "Granville : but n° 1, entre 28,0 s et 32,0 s"
    assert "entre 89,9 s et 90,0 s (lu en Q1" in one[1] and "passage absent de la vidéo" in one[1]


def test_result_page_timeline_p2_2545(monkeypatch):
    """P2-2545 : chronologie codée de la page résultat d'un match en deux liens : « chrono codé dans un morceau absent de
    la vidéo » → « absent des vidéos du match » (vidéo importée : inchangé)."""
    from pathlib import Path
    from types import SimpleNamespace

    import jinja2

    import match_stats_routes
    from analysis_result_clean_v2 import _mark_off_video
    from tests.test_goal_coded_in_unfilmed_piece_p2_1527 import CSV as CSV_1527, _two_files

    src = (Path(__file__).resolve().parents[1] / "templates" / "analysis_result_clean_v2.html").read_text()
    start = src.index("{% if e.hors_video_vu and e.video_s is not none %}")
    end = src.index("{% endif %}</td></tr>{% endfor %}", start) + len("{% endif %}")
    cell = jinja2.Template(src[start:end])
    monkeypatch.setattr(match_stats_routes, "_period_length_set", lambda db, match_id, observations=None: False)

    def mark(obs):
        monkeypatch.setattr(match_stats_routes, "_score_observations", lambda db, match: obs)
        summary = {"timeline": [{"periode": 2, "chrono": "07:10", "equipe": "B", "video_s": 91.0}]}
        _mark_off_video(None, SimpleNamespace(id=1), SimpleNamespace(csv_text=CSV_1527), summary, {}, None, None)
        return summary["timeline"][0]
    two = mark([dict(o, partie=1 if o["second"] < 90 else 2) for o in _two_files()])
    one = mark(_two_files())
    assert two.get("hors_video_liens") is True and "hors_video_liens" not in one
    assert "morceau absent des vidéos du match (début de P2" in cell.render(e=two)
    assert "morceau absent de la vidéo (début de P2" in cell.render(e=one)
