"""P3-63 : la chronologie unifiée affichait « confiance LOW » (code brut) pour les candidats automatiques ;
l'encadré des lectures du score écrivait « 0 changements … 0 événements confirmés »."""
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from services.unified_timeline import unified_timeline


def _detail(label):
    rows = unified_timeline(candidates=[{"second": 6, "event_type": "unclassified_action_candidate",
                                         "confidence_label": label, "summary": "Forte activité"}])
    rows = rows["rows"] if isinstance(rows, dict) else rows
    return rows[0]["detail"]


def test_candidate_confidence_is_written_in_french():
    assert _detail("LOW") == "Forte activité · Confiance faible"
    assert _detail("HIGH") == "Forte activité · Confiance élevée"
    assert "LOW" not in _detail("LOW")
    assert _detail("") == "Forte activité"


def test_zero_counts_are_singular_in_scoreboard_box():
    env = Environment(loader=FileSystemLoader(Path(__file__).resolve().parents[1] / "templates"),
                      autoescape=select_autoescape())
    html = env.get_template("analysis_scoreboard_evidence.html").render(snapshot={"diagnostics": {
        "outcome": "partial", "message": "m", "observations": 0, "score_readings": 0, "goal_candidates": 0,
        "verified_events": 0}, "automatic": {}})
    assert "0 changement de score candidat à vérifier · 0 événement confirmé." in html
    html = env.get_template("analysis_scoreboard_evidence.html").render(snapshot={"diagnostics": {
        "outcome": "partial", "message": "m", "observations": 3, "score_readings": 3, "goal_candidates": 2,
        "verified_events": 5}, "automatic": {}})
    assert "2 changements de score candidats à vérifier · 5 événements confirmés." in html
