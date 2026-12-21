"""P1-205 : une passe clé est une passe réussie dans toutes les sections (même définition partout)."""
from types import SimpleNamespace

from services.performance_intelligence import _statboard
from services.player_deep_metrics import player_deep_metrics


def _ev(kind, second=0):
    return SimpleNamespace(event_type=kind, second=second, confidence="CONFIRMED", note="", context_meta=None)


EVENTS = [_ev("pass_complete", 1), _ev("key_pass", 2), _ev("assist", 3), _ev("bad_pass", 4)]


def test_statboard_counts_key_pass_as_completed():
    board = _statboard(EVENTS)
    assert board["passes_completed"] == 3
    assert board["pass_attempts_tagged"] == 4
    assert board["pass_completion_pct"] == 75.0


def test_player_deep_metrics_counts_key_pass_as_completed():
    player = SimpleNamespace(id=1, name="A", cap_number=3, position="")
    metrics = player_deep_metrics(player, EVENTS)
    assert metrics["pass_attempts"] == 4
    assert metrics["pass_completion_pct"] == 75.0
