"""P3-36 : bibliothèque de matchs et page vision — pourcentages à décimale écrits à la française (« 33,3 % »),
comme le rapport statistique (P3-34), plus « 33.3% »."""
import re
from pathlib import Path

from jinja2 import Environment

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def _render_cell(name, **ctx):
    src = (TEMPLATES / name).read_text(encoding="utf-8")
    # Seule la cellule « % tir » est rendue (le reste du gabarit dépend de l'application).
    cell = re.search(r"<td>\{% if p\.(?:goals|shots)[^%]*%\}.*?\{% endif %\}</td>", src).group(0)
    return Environment().from_string(cell).render(**ctx)


def test_library_shot_percent_french():
    p = {"goals": 1, "shots": 3}
    for name in ("analysis_library_detail.html", "analysis_library_ultimate_detail.html"):
        out = _render_cell(name, p=p)
        assert "33,3 %" in out and "33.3" not in out, (name, out)


def test_vision_signals_french():
    src = (TEMPLATES / "vision.html").read_text(encoding="utf-8")
    assert "|round(1)}} %" not in src
    snippet = re.search(r"\{\{ \('%\.1f'\|format\(analysis\.avg_pool_ratio\*100\)\)\|replace\('\.', ','\) \}\} %", src).group(0)
    assert Environment().from_string(snippet).render(analysis={"avg_pool_ratio": 0.4567}) == "45,7 %"
