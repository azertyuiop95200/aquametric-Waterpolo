"""P2-2723 (sonde 712 `sonde_youtube_capture.py --avant-capture --feuilles juste --tableaux ecart --xml --duree 8`) : tableau
d'équipes 2 – 1, buts codés 1 – 1, feuille par joueuse 1 – 1 : « but manquant, en trop ou mal attribué ? » et « (1 but de cette
équipe sans joueuse sur la feuille) » sans dire que la feuille par joueuse compte comme le codage."""
import os
import re
from types import SimpleNamespace

import jinja2

import analysis_result_clean_v2 as res
import match_stats_routes as msr

SHEET = {"A": {"buts": 2}, "B": {"buts": 1}}
ROWS = [{"equipe": "A", "bonnet": 4, "buts": 1}, {"equipe": "B", "bonnet": 9, "buts": 1}]
NAMES = {"A": "Granville", "B": "Lille"}
LIKE = "— la feuille par joueuse importée compte aussi 1 – 1, comme le codage"


def _page(html):
    return html.replace("&#x27;", "'").replace("&#39;", "'")


def test_section_tableau_d_equipes():
    html = _page(msr._team_sheet_section(SHEET, ("Granville", "Lille"), {"A": 1, "B": 1}, [], box_rows=ROWS))
    assert f"buts codés 1 – 1 : but manquant, en trop ou mal attribué ? {LIKE}" in html
    # codage différent de la feuille : inchangé
    html = _page(msr._team_sheet_section(SHEET, ("Granville", "Lille"), {"A": 0, "B": 1}, [], box_rows=ROWS))
    assert "comme le codage" not in html
    # feuille d'une partie du match : rien n'est comparé
    html = _page(msr._team_sheet_section(SHEET, ("Granville", "Lille"), {"A": 1, "B": 1}, [], box_rows=ROWS,
                                         box_partial="la feuille par joueuse ne couvre qu'une partie du match"))
    assert "comme le codage" not in html


def _src(name):
    return open(os.path.join(os.path.dirname(res.__file__), "templates", name), encoding="utf-8").read()


def _result(player_goals, partial=""):
    frag = re.search(r'<p id="teamSheetWithCoding".*?</p>', _src("analysis_result_clean_v2.html"), re.S).group(0)
    tpl = jinja2.Environment().from_string("{% if stats_summary and team_sheet %}" + frag + "{% endif %}")
    return tpl.render(match=SimpleNamespace(id=1), stats_summary={"score": {"A": 1, "B": 1}, "names": NAMES},
                      team_sheet={"goals": {"A": 2, "B": 1}, "rejected_goals": None},
                      box_score={"player_goals": player_goals, "partial_scope": partial} if player_goals else None)


def _portable(player_goals):
    frag = re.search(r'\{% if ts.score_check and .*?</p>\{% endif %\}', _src("analysis_report_portable.html"), re.S).group(0)
    tpl = jinja2.Environment().from_string("{% set ts = team_sheet_report %}" + frag)
    return tpl.render(stats_summary={"score": {"A": 1, "B": 1}, "names": NAMES},
                      team_sheet_report={"goals": {"A": 2, "B": 1}, "rejected_goals": None, "score_check": {"message": "ok"}},
                      box_score={"player_goals": player_goals, "partial_scope": ""} if player_goals else None)


def test_page_resultat_et_rapport_exporte():
    for render in (_result, _portable):
        assert f"mal attribué ? {LIKE}" in render({"A": 1, "B": 1}), render.__name__
        assert "comme le codage" not in render({"A": 2, "B": 1})
        assert "comme le codage" not in render(None)
    assert "comme le codage" not in _result({"A": 1, "B": 1}, partial="partie du match")
