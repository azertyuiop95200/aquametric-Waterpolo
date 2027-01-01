"""P2-2571 : fin de Q2 non filmée où le score change, Q3 lue dès 7:00 (durée non réglée) — le rapport statistique et le
contrôle du score disent « (et début de Q3 si les périodes durent plus de 7:03) » (P2-2561), mais le libellé du
diagnostic (page résultat, rapport exporté, 00_README) disait seulement « fin de Q2 : … au moins 267 s de jeu absentes »."""
from services.analysis_diagnostics import analysis_diagnostics
from tests.test_period_end_next_start_p2_2561 import _rows


def _label(rows, period_s=None):
    diag = analysis_diagnostics({"observations": rows, "candidates": [], "summary": {}}, [], period_s=period_s)
    gaps = [g for g in diag["unfilmed_gaps"] if g.get("kind") == "period_end"]
    assert len(gaps) == 1
    return gaps[0]["label"], diag["message"]


def test_next_start_said_in_diagnostic():
    label, message = _label(_rows(420))
    assert label.startswith("fin de Q2 : dernier chrono lu 4:30")
    assert label.endswith("s de jeu absentes (et début de Q3 si les périodes durent plus de 7:03)")


def test_full_length_or_quiet_unchanged():
    label, _ = _label(_rows(479))
    assert label.endswith("s de jeu absentes")
    quiet = [dict(o, home_score=2) for o in _rows(420)]
    label, _ = _label(quiet)
    assert label.endswith("s de jeu absentes")


def test_short_floor_is_sure():
    label, _ = _label(_rows(150))
    assert label.endswith("(et début de Q3 : une période dure au moins 3:00)")
