"""P2-207 : la lecture tactique du rapport était un dictionnaire brut (« tone neutral », « requires tracking for »)."""
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from services.rating_labels import install_rating_labels

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def _render(tactical):
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=True)
    install_rating_labels(env)
    return env.get_template("tactical_summary.html").render(snapshot={"tactical": tactical})


TACTICAL = {
    "confidence": "INSUFFICIENT DATA", "event_count": 0, "explicit_phase_count": 0,
    "headline": [{"label": "Réussite au tir (tags)", "value": "50%", "detail": "1 but sur 2 tirs tagués"}],
    "remarks": [{"tone": "neutral", "title": "Pas encore assez de preuves", "text": "Ajoutez les débuts de phase.",
                 "evidence": "0 événement vérifié disponible."}],
    "phases": [{"key": "power_play", "label": "Supériorité (6c5)", "sequences": 0, "principles": ["se placer vite"],
                "patterns": ["4-2"], "requires_tracking_for": ["occupation des poteaux", "glissement défensif"],
                "summary": "Aucune séquence codée."}],
    "limitations": ["Les dispositifs ne sont pas affirmés sans suivi."],
}


def test_tactical_section_is_written_not_dumped():
    html = _render(TACTICAL)
    for raw in ("tone", "neutral", "requires tracking for", "power_play", "INSUFFICIENT", "explicit phase count"):
        assert raw not in html, raw
    for shown in ("Supériorité (6c5)", "Pas encore assez de preuves", "Preuve : 0 événement vérifié disponible.",
                  "occupation des poteaux · glissement défensif", "Réussite au tir (tags)", "50%",
                  "Les dispositifs ne sont pas affirmés sans suivi.", "se placer vite"):
        assert shown in html, shown


def test_empty_tactical_does_not_crash():
    html = _render({"confidence": "PRELIMINARY", "event_count": 5})
    assert "5 événements vérifiés" in html


def test_all_measurements_uses_the_written_summary():
    text = (TEMPLATES / "analysis_all_measurements.html").read_text(encoding="utf-8")
    assert "tactical_summary.html" in text and "render(snapshot.tactical" not in text


def test_coded_stats_are_pointed_to_not_ignored_silently():
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=True)
    install_rating_labels(env)
    html = env.get_template("tactical_summary.html").render(
        snapshot={"tactical": TACTICAL}, stats_summary={"events": 5}, match={"id": 12})
    assert "tacticalCodedNote" in html and "5 événements" in html and "/matches/12/statistiques" in html
    assert "tacticalCodedNote" not in _render(TACTICAL)
