"""P3-2171 (sonde 657 : `sonde_deux_fichiers.py --duree 7:00 --q2-fige 20 --lille-goal-unfilmed --code-lille 6:40
--tableaux mt-ecart --feuilles juste --sans-chrono --dater`) : le but de Lille, non daté au tableau, est rejeté. Le rappel
disait « Dont 1 tir (Lille 1) : nombre de tirs, réussite au tir et cadrage de cette équipe calculés SANS lui — à recoder
avec leur issue » : son issue (but) est connue, et c'est le SCORE codé qui est calculé sans lui."""
from types import SimpleNamespace

from analytics import app_bridge
import match_stats_routes as msr

MATCH = SimpleNamespace(team=SimpleNamespace(name="Granville"), opponent="Lille")
CODING = SimpleNamespace(team_a="Granville", team_b="Lille")


def _rejected(csv):
    sink = {}
    token = app_bridge.REJECTED_ROWS.set(sink)
    try:
        _, _, errors, _ = app_bridge.merge_csv_files([("m.csv", csv.encode())])
    finally:
        app_bridge.REJECTED_ROWS.reset(token)
    return app_bridge.rejected_shots(errors, sink)


def test_rejected_goal_said_as_goal_with_score():
    shots = _rejected("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n2,9:99,B,9,tir,but\n")
    assert shots == {"B": {"tirs": 1, "non_marques": 0, "buts": 1}}
    html = msr._rejected_shots_html(MATCH, CODING, shots)
    assert ("Dont 1 but (Lille 1) : score, buts, nombre de tirs et réussite au tir de cette équipe calculés SANS lui — "
            "à recoder (période, chrono).") in html
    assert "avec leur issue" not in html
    assert "score, buts, nombre de tirs et réussite au tir calculés sans lui" in msr._rejected_shots_text(shots)


def test_goal_among_rejected_shots_mentions_score():
    shots = {"B": {"tirs": 2, "non_marques": 1, "buts": 1}}
    html = msr._rejected_shots_html(MATCH, CODING, shots)
    assert "Dont 2 tirs (Lille 2)" in html and "(dont 1 but : score codé calculé sans lui)" in html


def test_old_summary_without_goal_count_unchanged():
    html = msr._rejected_shots_html(MATCH, CODING, {"B": {"tirs": 1, "non_marques": 0}})
    assert "Dont 1 tir (Lille 1)" in html and "à recoder avec leur issue" in html and "score" not in html


def _render(name, rj):
    from jinja2 import Environment, FileSystemLoader
    src = open(f"templates/{name}", encoding="utf-8").read()
    start = src.index("{% set rj = stats_summary.last_import_rejected %}")
    frag = src[start:src.index("{% endif %}", src.index("</p>", start)) + len("{% endif %}")]
    env = Environment(loader=FileSystemLoader("templates"))
    return env.from_string(frag).render(stats_summary={"last_import_rejected": rj}, match=SimpleNamespace(id=1))


def test_result_and_portable_pages_say_rejected_goal():
    rj = {"count": 1, "shots": 1, "goals": 1, "at": "20:47", "text": "1 ligne ou fichier rejeté, non compté",
          "changed": False}
    for name in ("analysis_result_clean_v2.html", "analysis_report_portable.html"):
        html = _render(name, rj)
        assert "dont 1 but : score, buts, tirs et réussite au tir calculés sans lui" in html, name
        assert "surestimée" not in html and "dont 1 tir" not in html, name
    rj = dict(rj, goals=0)
    assert "dont 1 tir : tirs, réussite au tir et cadrage calculés sans lui" in _render("analysis_result_clean_v2.html", rj)
