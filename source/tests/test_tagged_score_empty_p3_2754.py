"""P3-2754 (sonde 715, rapport coach d'un lien YouTube sans événement vérifié) : la carte « Score tagué » affichait « —–— »
alors que les autres cartes sans données affichent « — » ; avec des événements d'un seul camp : « 1–— » (inchangé)."""
from types import SimpleNamespace

from services import reporting


def _headline(events, monkeypatch):
    monkeypatch.setattr(reporting, "analyze_match_tactics", lambda m: {})
    monkeypatch.setattr("services.event_evidence.verified_events", lambda ev: list(ev))
    monkeypatch.setattr(reporting, "_perspective", lambda e: e.side)
    report = reporting.build_match_report(SimpleNamespace(events=events, id=1))
    return next(h for h in report["headline"] if h["label"] == "Score tagué")


def test_no_verified_event_dash(monkeypatch):
    assert _headline([], monkeypatch)["value"] is None


def test_one_side_kept(monkeypatch):
    ev = SimpleNamespace(event_type="goal", second=10.0, side="for", context_meta=None)
    assert _headline([ev], monkeypatch)["value"] == "1–—"
