"""P3-2711 (sonde 711 `sonde_un_fichier_pause.py --pause 30 --q3-codage --dater --feuilles mt-juste --tableaux ecart --xlsx
classeur-equipes --duree 7`) : tableau d'équipes 3 – 1, buts codés 2 – 0 : « but manquant, en trop ou mal attribué ? » taisait
que le but de Lille rejeté à l'import fait exactement l'écart de Lille (seul celui de Granville reste à expliquer)."""
from types import SimpleNamespace

import match_stats_routes as msr


def _setup(monkeypatch, rejected):
    monkeypatch.setattr(msr, "_rejected_goals", lambda m, c: rejected)
    monkeypatch.setattr(msr, "_names", lambda m, c: ("Granville", "Lille"))
    return SimpleNamespace(id=1)


def test_one_team_gap_explained(monkeypatch):
    match = _setup(monkeypatch, {"B": 1})
    assert msr._rejected_goals_partial_gap(match, None, {"A": 1, "B": 1}) == (
        "1 but de Lille rejeté à l'import, non compté (à recoder) : il explique l'écart de Lille ; Granville : but manquant, "
        "en trop ou mal attribué ?")
    html = msr._team_sheet_section({"A": {"buts": 3}, "B": {"buts": 1}}, ("Granville", "Lille"), {"A": 2, "B": 0}, [],
                                   rejected_gap=msr._rejected_goals_partial_gap(match, None, {"A": 1, "B": 1}))
    assert "buts codés 2 – 0 : 1 but de Lille rejeté à l'import" in html.replace("&#x27;", "'")


def test_nothing_when_whole_or_no_exact_match(monkeypatch):
    match = _setup(monkeypatch, {"B": 1})
    assert msr._rejected_goals_partial_gap(match, None, {"A": 0, "B": 1}) == ""  # écart entier : P2-2681
    assert msr._rejected_goals_partial_gap(match, None, {"A": 1, "B": 2}) == ""  # rejet ≠ écart de Lille
    _setup(monkeypatch, {})
    assert msr._rejected_goals_partial_gap(match, None, {"A": 1, "B": 1}) == ""
