"""P3-2713 (sonde 711 `sonde_youtube_capture.py --parties 2 --xml --feuilles ecart --tableaux mt-juste --xlsx fichiers
--duree 8`) : « Granville : 2 buts sur la feuille importée, 1 dans le codage. » sans dire que le tableau d'équipes importé
(match entier) compte 1 but de Granville, comme le codage."""
from types import SimpleNamespace

import match_stats_routes as msr

NAMES = ("Granville", "Lille")
GAP = "Granville : 2 buts sur la feuille importée, 1 dans le codage."


def _setup(monkeypatch, sheet, note="", partial=False):
    monkeypatch.setattr(msr, "_box_period_note", lambda db, m: note)
    monkeypatch.setattr(msr, "_is_video_journal_team_sheet", lambda db, m: False)
    monkeypatch.setattr(msr, "_team_sheet", lambda db, m: sheet)
    monkeypatch.setattr(msr, "_team_sheet_scope", lambda db, m, ev: ("", partial))
    return SimpleNamespace(id=1)


def test_team_sheet_agrees_with_coding(monkeypatch):
    match = _setup(monkeypatch, {"A": {"buts": 1}, "B": {"buts": 1}})
    assert msr._box_gaps_with_team_sheet(None, match, [GAP, "Granville #4 : 3 tirs sur la feuille, 1 dans le codage."],
                                         NAMES) == [
        "Granville : 2 buts sur la feuille importée, 1 dans le codage — le tableau d'équipes importé en compte 1, comme le "
        "codage : la feuille est plutôt à vérifier.", "Granville #4 : 3 tirs sur la feuille, 1 dans le codage."]


def test_nothing_otherwise(monkeypatch):
    match = _setup(monkeypatch, {"A": {"buts": 2}, "B": {"buts": 1}})
    assert msr._box_gaps_with_team_sheet(None, match, [GAP], NAMES) == [GAP]  # tableau comme la feuille
    match = _setup(monkeypatch, {"A": {"buts": 1}, "B": {"buts": 1}}, partial=True)
    assert msr._box_gaps_with_team_sheet(None, match, [GAP], NAMES) == [GAP]  # tableau d'une partie du match
    match = _setup(monkeypatch, {"A": {"buts": 1}, "B": {"buts": 1}}, note="Feuille de P1 seulement.")
    assert msr._box_gaps_with_team_sheet(None, match, [GAP], NAMES) == [GAP]  # feuille d'une partie du match
    match = _setup(monkeypatch, None)
    assert msr._box_gaps_with_team_sheet(None, match, [GAP], NAMES) == [GAP]
