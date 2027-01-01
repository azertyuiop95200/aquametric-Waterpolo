"""P3-1800 (sonde 620 : lien YouTube capturé, feuilles par joueuse de P1–P4 à 1–1 + tableau d'équipes par mi-temps à 2–1) :
la page Statistiques disait « dans l'ordre du total de la feuille importée (2–1) » puis « Buts de la feuille de P1 : 1–1, comme
le tableau à ce moment » — le 2–1 est celui du tableau d'équipes (qui complète la feuille), deux fichiers mélangés dans une même
phrase, alors que la page résultat le nommait « tableau d'équipes » (P3-1773). Maintenant : même contrôle que la page résultat."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")
ROWS = [{"equipe": "A", "joueur": "4", "buts": 1}, {"equipe": "B", "joueur": "9", "buts": 1}]


def _run(monkeypatch, team):
    import analytics.app_bridge as bridge
    import analytics.box_score as bs
    from services import analysis_product
    calls = []

    def fake_check(goals, ocr, **kw):
        calls.append((goals, kw.get("sheet_period_goals")))
        return {"status": "partiel", "message": "… dans l'ordre du total de la feuille importée (2–1) …"}
    monkeypatch.setattr(bridge, "score_check", fake_check)
    monkeypatch.setattr(analysis_product, "cached_snapshot",
                        lambda db, match: {"diagnostics": {"latest_repeated_score": {"left": 1, "right": 1}}})
    monkeypatch.setattr(msr, "_box_score", lambda db, mid: SimpleNamespace(csv_text="x"))
    monkeypatch.setattr(bs, "from_csv", lambda text: [dict(r) for r in ROWS])
    monkeypatch.setattr(msr, "_box_rows", lambda db, match: [dict(r) for r in ROWS])
    monkeypatch.setattr(msr, "_team_sheet", lambda db, match: team)
    monkeypatch.setattr(msr, "_sheet_period_goals_arg", lambda db, match, text: {1: {"A": 1, "B": 1}})
    html = msr._scoreboard_check_html(None, MATCH, None, ("Granville", "Lille"))
    return html, calls


def test_team_sheet_giving_the_score_is_named_and_its_halves_used(monkeypatch):
    team = {"A": {"buts": 2}, "B": {"buts": 1}, "mi_temps": {1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}}}
    html, calls = _run(monkeypatch, team)
    assert calls[-1][0] == {"A": 2, "B": 1}
    assert calls[-1][1] == {"halves": True, "doc": "tableau", 1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}}
    assert "dans l&#x27;ordre du total du tableau d&#x27;équipes importé (2–1)" in html and "feuille importée" not in html


def test_player_sheet_kept_when_team_sheet_does_not_give_the_score(monkeypatch):
    # tableau d'équipes plus petit pour Lille (buts des joueuses gardés pour Lille) : feuilles par joueuse, mot inchangé
    team = {"A": {"buts": 2}, "B": {"buts": 0}, "mi_temps": {1: {"A": 2, "B": 0}, 2: {"A": 0, "B": 0}}}
    html, calls = _run(monkeypatch, team)
    # P2-2674 : buts par période du tableau d'équipes joints sous « other » (contrôle croisé), feuille toujours contrôlée
    assert {k: v for k, v in calls[-1][1].items() if k != "other"} == {1: {"A": 1, "B": 1}} and "feuille importée" in html
    assert calls[-1][1].get("other", {}).get(1) == {"A": 2, "B": 0}
    # tableau égal à la feuille : feuille par joueuse (rien de complété)
    html, calls = _run(monkeypatch, {"A": {"buts": 1}, "B": {"buts": 1}})
    assert calls[-1][1] == {1: {"A": 1, "B": 1}} and "feuille importée" in html


def test_team_gives_whole_score_helper():
    assert msr._team_gives_whole_score(ROWS, {"A": 2, "B": 1}, {"A": {"buts": 2}, "B": {"buts": 1}})
    assert not msr._team_gives_whole_score(ROWS, {"A": 1, "B": 1}, {"A": {"buts": 1}, "B": {"buts": 1}})
    assert not msr._team_gives_whole_score(ROWS, {"A": 2, "B": 1}, None)
    assert not msr._team_gives_whole_score(ROWS, {"A": 2, "B": 1}, {"A": {"buts": 2}, "B": {}})
