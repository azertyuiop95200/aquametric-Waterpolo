"""P2-153 : libellés français des types d'événements et phases de la page du match."""
import ast
from pathlib import Path

from services.event_labels import EVENT_TYPE_LABELS, PHASE_LABELS, event_label, phase_label

MAIN = Path(__file__).resolve().parents[1] / "main.py"


def _tuple(name):
    tree = ast.parse(MAIN.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(name)


def test_every_manual_event_type_and_phase_has_a_french_label():
    assert set(_tuple("EVENT_TYPES")) <= set(EVENT_TYPE_LABELS)
    assert set(_tuple("PHASE_TAGS")) <= set(PHASE_LABELS)


def test_labels_are_french_and_unknown_values_stay_readable():
    assert event_label("goal") == "But" and event_label("whistle") == "Coup de sifflet"
    assert phase_label("power_play") == "Supériorité (6c5)"
    assert event_label("mon_type") == "Mon type" and event_label(None) == "—"
    assert phase_label("") == "—"
