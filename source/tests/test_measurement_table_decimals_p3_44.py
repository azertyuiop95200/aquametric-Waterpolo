"""P3-44 : tableau « Toutes les statistiques du match » (macro ``measurement_tables.render``) — nombres décimaux
à la française et sans bruit flottant (« 12,346 », « 0,3 », « 40 ») ; entiers, booléens et « non mesuré » inchangés.
Le gabarit reste rendu par des environnements Jinja sans globals (export HTML, tests)."""
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def _render(value):
    env = Environment(loader=FileSystemLoader(TEMPLATES))
    html = env.from_string("{% from 'measurement_tables.html' import render %}{{ render(v, {}) }}").render(v=value)
    return {k: re.sub(r"\s+", " ", v).strip()
            for k, v in re.findall(r'<th scope="row">([^<]*)</th><td>(.*?)</td>', html, flags=re.S)}


def test_floats_french_without_float_noise():
    cells = _render({"mean": 12.3456, "share": 0.1 + 0.2, "pct": 40.0, "small": 0.05})
    assert cells == {"mean": "12,346", "share": "0,3", "pct": "40", "small": "0,05"}


def test_integers_booleans_and_missing_unchanged():
    cells = _render({"goals": 3, "zero": 0, "yes": True, "no": False, "missing": None, "text": "v1.2"})
    assert cells["goals"] == "3" and cells["zero"] == "0"
    assert cells["yes"] == "Oui" and cells["no"] == "Non"
    assert "non mesuré" in cells["missing"]
    assert cells["text"] == "v1.2"


def test_list_of_floats_french():
    env = Environment(loader=FileSystemLoader(TEMPLATES))
    html = env.from_string("{% from 'measurement_tables.html' import render %}{{ render(v, {}) }}").render(v={"vals": [1.25, 2]})
    assert "1,25" in html and "1.25" not in html
