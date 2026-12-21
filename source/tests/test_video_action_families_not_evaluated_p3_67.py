"""P3-67 : moteur d'actions jamais passé (non configuré) : « Visibilité de chaque famille de mesures » listait 10 fois
« Cette famille n'a pas été évaluée par le moteur ». Une phrase les résume ; dès qu'une famille a une observation, le
détail par famille revient."""
from pathlib import Path
from types import SimpleNamespace

from jinja2 import Environment, FileSystemLoader, select_autoescape

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def _render(families):
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape())
    actions = {"status": "not_configured", "message": "m", "families": families, "physical": [], "segments": [],
               "events": [], "duration_seconds": 0}
    return env.get_template("analysis_video_actions.html").render(
        snapshot={"video_actions": actions}, match=SimpleNamespace(team=SimpleNamespace(name="A"), opponent="B"))


def test_no_family_evaluated_is_one_sentence():
    html = _render([{"label": f"F{i}", "observations": []} for i in range(10)])
    assert 'id="familiesNotEvaluated"' in html and "Aucune des 10 familles" in html
    assert "Cette famille n’a pas été évaluée par le moteur" not in html


def test_evaluated_family_keeps_the_detail():
    html = _render([{"label": "Tirs", "observations": [{"start": 0, "end": 5, "status": "visible", "reason": "ok"}]},
                    {"label": "Passes", "observations": []}])
    assert 'id="familiesNotEvaluated"' not in html
    assert "Visibilité de chaque famille de mesures" in html and "Cette famille n’a pas été évaluée" in html
