"""P2-2681 (sonde 708 : `sonde_deux_fichiers.py --doublon xml --sup-trou --feuilles ecart --tableaux mt-ecart --xlsx
classeur-equipes --duree 7:00`) : le 3ᵉ but de Granville (chrono invalide) est rejeté à l'import ; l'en-tête disait « il
explique tout l'écart », mais la section « Tableau d'équipes importé » (page Statistiques) et la page résultat disaient
encore « score du tableau 3 – 1, buts codés 2 – 1 : but manquant, en trop ou mal attribué ? »."""
import os
import re
from types import SimpleNamespace

import jinja2

import analysis_result_clean_v2 as res
import match_stats_routes as msr

SHEET = {"A": {"buts": 3}, "B": {"buts": 1}}
WHOLE = "1 but de Granville rejeté à l'import, non compté (à recoder) — il explique tout l'écart"


def test_team_sheet_section_names_rejected_goal():
    html = msr._team_sheet_section(SHEET, ("Granville", "Lille"), {"A": 2, "B": 1}, [], rejected_gap=WHOLE)
    assert f"score du tableau 3 – 1, buts codés 2 – 1 : {WHOLE}" in html.replace("&#x27;", "'")
    assert "mal attribué" not in html
    html = msr._team_sheet_section(SHEET, ("Granville", "Lille"), {"A": 2, "B": 1}, [])
    assert "but manquant, en trop ou mal attribué ?" in html


def test_rejected_goals_summary(monkeypatch):
    match = SimpleNamespace(id=1)
    monkeypatch.setattr(msr, "_coding", lambda db, mid: object())
    monkeypatch.setattr(msr, "_rejected_goals", lambda m, c: {"A": 1})
    assert res._team_sheet_rejected_goals(None, match) == {"A": 1, "B": 0}
    monkeypatch.setattr(msr, "_rejected_goals", lambda m, c: {"A": 1, "?": 1})
    assert res._team_sheet_rejected_goals(None, match) is None  # équipe inconnue : rien n'est deviné
    monkeypatch.setattr(msr, "_rejected_goals", lambda m, c: {})
    assert res._team_sheet_rejected_goals(None, match) is None


def _render(rejected, coded):
    path = os.path.join(os.path.dirname(res.__file__), "templates", "analysis_result_clean_v2.html")
    src = open(path, encoding="utf-8").read()
    frag = re.search(r'<p id="teamSheetWithCoding".*?</p>', src, re.S).group(0)
    tpl = jinja2.Environment().from_string("{% if stats_summary and team_sheet %}" + frag + "{% endif %}")
    return tpl.render(match=SimpleNamespace(id=1),
                      stats_summary={"score": {"A": coded[0], "B": coded[1]}, "names": {"A": "Granville", "B": "Lille"}},
                      team_sheet={"goals": {"A": 3, "B": 1}, "rejected_goals": rejected})


def test_result_page_names_rejected_goal():
    out = _render({"A": 1, "B": 0}, (2, 1))
    assert "différent du score codé : 1 but de Granville rejeté à l’import, non compté (à recoder) — il explique tout l’écart" in out
    assert "mal attribué" not in out
    assert "mal attribué ?" in _render({"A": 1, "B": 0}, (1, 1))  # écart plus grand que les buts rejetés
    assert "mal attribué ?" in _render(None, (2, 1))
    assert "différent" not in _render({"A": 1, "B": 0}, (3, 1))
