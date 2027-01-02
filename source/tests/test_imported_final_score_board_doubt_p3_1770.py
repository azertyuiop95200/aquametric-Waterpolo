"""P3-1770 : en-tête « Score final 3 – 1 (tableau d'équipes importé), sans chronologie » affirmé sans réserve alors que le
tableau de score lu par la vidéo contredit le fichier de période (sonde 617 : tableau d'équipes de P1 2–0, tableau de score
1–0 au début de P2 ; l'écart n'était dit qu'en fin de rapport). Maintenant : « … ; à vérifier : tableau d'équipes différent
du tableau de score lu par la vidéo en fin de P1 »."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")
SHEET = {"periodes": {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}}}


def _patch(monkeypatch, notes, seen=None):
    def fake(db, match, per, label, halves, source="feuille"):
        if seen is not None:
            seen.append((per, label, halves, source))
        return list(notes)
    monkeypatch.setattr(msr, "_period_sheets_board_checks", fake)
    monkeypatch.setattr(msr, "_coding", lambda db, mid: None)


def test_team_sheet_contradicted_at_end_of_p1(monkeypatch):
    seen = []
    _patch(monkeypatch, ["Fin de P1 : tableau d'équipes, score de P1 Granville 2 – 0 Lille, tableau de score lu au début de P2 …",
                         "Fin de P2 : même écart entre le tableau d'équipes et le tableau de score qu'à la fin de la période "
                         "précédente (aucun écart nouveau dans cette période)."], seen)
    assert msr._final_score_board_doubt(None, MATCH, SHEET, None) == (
        " ; à vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en fin de P1")
    assert seen == [(SHEET["periodes"], {"A": "Granville", "B": "Lille"}, False, "tableau")]


def test_halves_and_several_periods_and_player_sheets(monkeypatch):
    seen = []
    _patch(monkeypatch, ["Fin de P2 : …", "P4 (fin de période non lue au tableau) : tableau lu en P4 1:00 …"], seen)
    assert msr._final_score_board_doubt(None, MATCH, {"mi_temps": {1: {"A": 1, "B": 0}}}, None).endswith(
        "tableau d'équipes différent du tableau de score lu par la vidéo en fin de P2 et en P4 1:00 (fin de P4 non lue)")  # P3-2200
    assert seen[-1][2] is True and seen[-1][3] == "tableau"
    monkeypatch.setattr(msr, "_box_score", lambda db, mid: SimpleNamespace(csv_text="x"))
    monkeypatch.setattr(msr, "_box_period_goals", lambda db, match, text: ({1: {"A": 2, "B": 0}}, False))
    assert msr._final_score_board_doubt(None, MATCH, None, [{"equipe": "A"}]).startswith(
        " ; à vérifier : feuilles différentes du tableau de score lu par la vidéo en fin de P")
    assert seen[-1] == ({1: {"A": 2, "B": 0}}, {"A": "Granville", "B": "Lille"}, False, "feuille")


def test_nothing_when_board_agrees_or_check_fails(monkeypatch):
    _patch(monkeypatch, [])
    assert msr._final_score_board_doubt(None, MATCH, SHEET, None) == ""

    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(msr, "_period_sheets_board_checks", boom)
    assert msr._final_score_board_doubt(None, MATCH, SHEET, None) == ""


def test_header_carries_the_doubt(monkeypatch):
    _patch(monkeypatch, ["Fin de P1 : …"])
    monkeypatch.setattr(msr, "_box_rows", lambda db, match: [])
    monkeypatch.setattr(msr, "_team_sheet", lambda db, match: SHEET)
    monkeypatch.setattr(msr, "_is_video_journal_box", lambda db, match: False)
    monkeypatch.setattr(msr, "_is_video_journal_team_sheet", lambda db, match: False)
    monkeypatch.setattr(msr, "_team_sheet_scope", lambda db, match, ev: (ev, ""))
    monkeypatch.setattr(msr.team_sheet_mod, "score", lambda sheet: "3 – 1")
    assert msr._imported_final_score(None, MATCH) == (
        "3 – 1 (tableau d'équipes importé ; à vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en fin de P1)")


# P3-1771 : score final de la feuille par joueuse contredit par le tableau d'équipes importé (qui compte moins de buts)
def test_player_sheet_final_score_contradicted_by_smaller_team_sheet():
    totals = {"A": {"buts": 2}, "B": {"buts": 2}}
    small = {"A": {"buts": 2}, "B": {"buts": 1}}
    assert msr._final_score_team_sheet_doubt(small, {"A": 2, "B": 2}, totals) == (
        " ; à vérifier : le tableau d'équipes importé dit 2 – 1")
    # tableau égal, ou plus grand (buts sans joueuse : il complète la feuille et devient la source) : rien
    assert msr._final_score_team_sheet_doubt({"A": {"buts": 2}, "B": {"buts": 2}}, {"A": 2, "B": 2}, totals) == ""
    assert msr._final_score_team_sheet_doubt({"A": {"buts": 3}, "B": {"buts": 2}}, {"A": 3, "B": 2}, totals, True) == ""
    # mixte : plus grand pour A (source dite), plus petit pour B (buts de la feuille gardés)
    assert msr._final_score_team_sheet_doubt({"A": {"buts": 3}, "B": {"buts": 1}}, {"A": 3, "B": 2}, totals, True) == (
        " et feuille par joueuse ; à vérifier : le tableau d'équipes importé seul dit 3 – 1, la feuille par joueuse seule 2 – 2")
    # pas de tableau, buts illisibles : rien
    assert msr._final_score_team_sheet_doubt(None, {"A": 2, "B": 2}, totals) == ""
    assert msr._final_score_team_sheet_doubt({"A": {}, "B": {"buts": 1}}, {"A": 2, "B": 2}, totals) == ""


def test_header_player_sheet_with_smaller_team_sheet(monkeypatch):
    _patch(monkeypatch, [])
    rows = [{"equipe": "A", "buts": 2}, {"equipe": "B", "buts": 2}]
    monkeypatch.setattr(msr, "_box_rows", lambda db, match: rows)
    monkeypatch.setattr(msr, "_box_period_note", lambda db, match: "")
    monkeypatch.setattr(msr, "_team_sheet", lambda db, match: {"A": {"buts": 2}, "B": {"buts": 1}})
    monkeypatch.setattr(msr, "_is_video_journal_box", lambda db, match: False)
    monkeypatch.setattr(msr, "_is_video_journal_team_sheet", lambda db, match: False)
    monkeypatch.setattr(msr, "_team_sheet_scope", lambda db, match, ev: (ev, ""))
    monkeypatch.setattr(msr, "_box_goals", lambda db, match: {"A": 2, "B": 2})
    monkeypatch.setattr(msr, "_box_score", lambda db, mid: None)
    assert msr._imported_final_score(None, MATCH) == (
        "2 – 2 (feuille par joueuse importée ; à vérifier : le tableau d'équipes importé dit 2 – 1)")


# P3-1772 : sans codage, l'en-tête de la page résultat (« 2 – 1 tableau d'équipes importé … ») et le rapport exporté
# (« Score final 2 – 1 : celui du tableau … ») affirmaient le score sans la réserve du tableau de score lu en fin de période.
def _result_and_report(monkeypatch, files):
    import re
    import uuid
    from fastapi.testclient import TestClient
    from main import app
    seen = []

    def fake(db, match, sheet, rows):
        seen.append("tableau" if sheet is not None else "feuilles")
        return " ; à vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en fin de P1"
    monkeypatch.setattr(msr, "_final_score_board_doubt", fake)
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p31772-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Caen {uuid.uuid4().hex[:6]}"
    r = client.post("/stats/import/new", files=[("files", (n, c.format(t=team).encode(), "text/csv")) for n, c in files],
                    data={"team_name": team, "category": "Women", "opponent": "Sète"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    flat = lambda h: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).replace("&#39;", "'").replace("&#x27;", "'")
    return (flat(client.get(f"/matches/{mid}/analysis/result").text),
            flat(client.get(f"/matches/{mid}/analysis/report.html").text), seen)


def test_result_hero_and_report_team_sheet_only(monkeypatch):
    res, rep, seen = _result_and_report(monkeypatch, [("bilan.csv", "Statistique;{t};Sète\nButs;2;1\nTirs;9;7\n")])
    doubt = "à vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en fin de P1"
    assert "tableau de totaux par équipe importé ; " + doubt in res, res[:3000]
    assert "À vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en fin de P1." in rep, rep[-4000:]
    assert seen and set(seen) == {"tableau"}


def test_result_hero_and_report_player_sheet_completed_by_team_sheet(monkeypatch):
    res, rep, seen = _result_and_report(monkeypatch, [("feuille.csv", "Equipe;Numero;Nom;Buts;Tirs\n{t};3;Ana;1;4\nSète;7;Cy;1;3\n"),
                                                     ("bilan.csv", "Statistique;{t};Sète\nButs;2;1\n")])
    assert "feuille par joueuse : 1 – 1) ; à vérifier : tableau d'équipes différent" in res, res[:3000]
    assert "À vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en fin de P1." in rep, rep[-4000:]
    assert "tableau" in seen


# P3-1773 : page résultat, feuille par joueuse complétée par le tableau d'équipes (score entièrement celui du tableau) : contrôle
# avec le tableau de score fait avec les buts par période DU TABLEAU et nommé « tableau d'équipes » (avant : « total de la feuille
# importée (2–1) » puis « Buts de la feuille de P1 : 1–1 », deux fichiers mélangés).
def test_result_box_check_uses_team_sheet_periods_when_it_gives_the_score(monkeypatch):
    import analysis_result_clean_v2 as res
    import analytics.app_bridge as bridge
    team = {"A": {"buts": 2}, "B": {"buts": 1}, "periodes": {1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0},
                                                              3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}}
    calls = []

    def fake_check(goals, ocr, **kw):
        calls.append((goals, kw.get("sheet_period_goals")))
        return {"status": "partiel", "message": "… dans l'ordre du total de la feuille importée (2–1) …"}
    monkeypatch.setattr(bridge, "score_check", fake_check)
    monkeypatch.setattr(msr, "_box_score", lambda db, mid: SimpleNamespace(csv_text="x"))
    monkeypatch.setattr(msr, "_team_sheet", lambda db, match: team)
    monkeypatch.setattr(msr, "_sheet_period_goals_arg", lambda db, match, text: {1: {"A": 1, "B": 1}})
    monkeypatch.setattr(msr, "_final_score_board_doubt", lambda *a: "")
    import analytics.box_score as bs
    monkeypatch.setattr(bs, "from_csv", lambda text: [{"equipe": "A", "joueur": "3", "buts": 1},
                                                      {"equipe": "B", "joueur": "7", "buts": 1}])
    out = res._box_score_summary(None, MATCH, {"diagnostics": {"latest_repeated_score": {"left": 1, "right": 1}}})
    assert out["goals"] == {"A": 2, "B": 1} and out["goals_from_team_sheet"]
    assert calls[-1][1]["doc"] == "tableau" and calls[-1][1][1] == {"A": 2, "B": 1}
    assert out["score_check"]["message"] == "… dans l'ordre du total du tableau d'équipes importé (2–1) …"
    # tableau qui ne donne pas tout le score (plus petit pour Lille : buts de la feuille gardés) : feuilles par joueuse, mot inchangé
    team.update({"B": {"buts": 0}})
    out = res._box_score_summary(None, MATCH, {"diagnostics": {"latest_repeated_score": {"left": 1, "right": 1}}})
    # P3-2692 : le tableau d'équipes est joint sous la clé « other » (comme sur la page Statistiques, P2-2674) ; les buts des
    # feuilles par joueuse passés restent exactement les mêmes.
    assert {k: v for k, v in calls[-1][1].items() if k != "other"} == {1: {"A": 1, "B": 1}}
    assert calls[-1][1]["other"] == team["periodes"]
    assert "feuille importée" in out["score_check"]["message"]
