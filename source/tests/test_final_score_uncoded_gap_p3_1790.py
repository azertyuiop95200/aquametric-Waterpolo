"""P3-1790 (sonde 619) : en-tête d'un codage partiel « 2 – 1 score codé partiel : périodes 3, 4 non codées · score final 3 – 1
(tableau d'équipes importé) » alors que le même fichier donne 0 but à la mi-temps non codée (tableau de MT2 0 – 0) : l'en-tête
laissait croire que l'écart venait des périodes non codées. Maintenant : « … ; à vérifier : écart avec le score codé (2 – 1) non
expliqué par les périodes non codées (tableau d'équipes de MT2 : 0 – 0) ». Rien n'est corrigé."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import analytics.events as ev
import match_stats_routes as msr

MATCH = SimpleNamespace(id=1, team=SimpleNamespace(name="Granville"), opponent="Lille")


def _goal(team, period):
    return {"type": "tir", "issue": "but", "equipe": team, "periode": period}


CODED = [_goal("A", 1), _goal("B", 2), _goal("A", 2)]  # 2 – 1 codé en P1 et P2, P3 / P4 non codées


def _patch(monkeypatch, events=CODED, box_goals=({}, False)):
    monkeypatch.setattr(msr, "_coding", lambda db, mid: SimpleNamespace(csv_text="x"))
    monkeypatch.setattr(msr, "_period_settings", lambda db, mid: (480, None))
    monkeypatch.setattr(ev, "load_events", lambda text, period_s=None, overtime_s=None: (list(events), []))
    monkeypatch.setattr(msr, "_box_score", lambda db, mid: SimpleNamespace(csv_text="y"))
    monkeypatch.setattr(msr, "_box_period_goals", lambda db, match, text: box_goals)


def test_half_time_team_sheet_gap_not_in_uncoded_half(monkeypatch):
    _patch(monkeypatch)
    sheet = {"mi_temps": {1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}}
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1}, sheet) == (
        " ; à vérifier : écart avec le score codé (2 – 1) non expliqué par les périodes non codées "
        "(tableau d'équipes de MT2 : 0 – 0)")
    # écart expliqué par la mi-temps non codée (1 but de Granville en MT2) : rien
    sheet_ok = {"mi_temps": {1: {"A": 2, "B": 1}, 2: {"A": 1, "B": 0}}}
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1}, sheet_ok) == ""


def test_quarter_files_and_player_sheets(monkeypatch):
    _patch(monkeypatch, box_goals=({1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}, False))
    sheet = {"periodes": {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}}
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1}, sheet).endswith(
        "(tableau d'équipes de P3, P4 : 0 – 0)")
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1}, None).endswith(
        "(feuilles de P3, P4 : 0 – 0)")


def test_nothing_when_unknown(monkeypatch):
    # valeur absente d'une période non codée : jamais prise pour zéro
    _patch(monkeypatch)
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1}, {"periodes": {3: {"A": 0, "B": 0}}}) == ""
    # mi-temps codée en partie (P3 codée, P4 non) : buts non codés inséparables
    _patch(monkeypatch, events=CODED + [{"type": "faute", "equipe": "A", "periode": 3}])
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1},
                                              {"mi_temps": {1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}}) == ""
    # aucun tir codé : score codé inconnu
    _patch(monkeypatch, events=[{"type": "faute", "equipe": "A", "periode": 1}])
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1},
                                              {"mi_temps": {1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}}) == ""
    # toutes les périodes codées : pas d'en-tête partiel
    _patch(monkeypatch, events=CODED + [{"type": "faute", "equipe": "A", "periode": p} for p in (3, 4)])
    assert msr._final_score_uncoded_gap_doubt(None, MATCH, {"A": 3, "B": 1},
                                              {"periodes": {3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}}) == ""


def test_header_single_check_word(monkeypatch):
    _patch(monkeypatch)
    sheet = {"mi_temps": {1: {"A": 3, "B": 1}, 2: {"A": 0, "B": 0}}, "A": {"buts": 3}, "B": {"buts": 1}}
    monkeypatch.setattr(msr, "_box_rows", lambda db, match: [])
    monkeypatch.setattr(msr, "_team_sheet", lambda db, match: sheet)
    monkeypatch.setattr(msr, "_is_video_journal_box", lambda db, match: False)
    monkeypatch.setattr(msr, "_is_video_journal_team_sheet", lambda db, match: False)
    monkeypatch.setattr(msr, "_team_sheet_scope", lambda db, match, e: (e, ""))
    monkeypatch.setattr(msr.team_sheet_mod, "score", lambda s: "3 – 1")
    monkeypatch.setattr(msr, "_final_score_board_doubt",
                        lambda db, match, sh, rows: " ; à vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en fin de P2")
    assert msr._imported_final_score(None, MATCH) == (
        "3 – 1 (tableau d'équipes importé ; à vérifier : tableau d'équipes différent du tableau de score lu par la vidéo en fin "
        "de P2 ; écart avec le score codé (2 – 1) non expliqué par les périodes non codées (tableau d'équipes de MT2 : 0 – 0))")
    assert msr._one_check_word("") == "" and msr._one_check_word(" et feuille") == " et feuille"
