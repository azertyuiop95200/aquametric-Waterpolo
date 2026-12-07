"""P2-185 : mi-temps du Tracking 3D pré-remplie depuis le codage du match rattaché, seulement si le décalage est saisi."""
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from services.tracking_setup import job_halftime_from_match

ROOT = Path(__file__).resolve().parents[1]


def test_job_halftime_uses_entered_offset():
    # instant match = instant tâche + décalage → la mi-temps du match à 1500 s, décalage +300 s → 1200 s dans la tâche.
    assert job_halftime_from_match(1500.0, 300.0, 3600.0) == 1200.0
    assert job_halftime_from_match(1500.0, -100.0, None) == 1600.0


def test_job_halftime_never_guessed():
    assert job_halftime_from_match(None, 0.0) is None          # mi-temps non codée
    assert job_halftime_from_match(1500.0, None) is None       # décalage inconnu
    assert job_halftime_from_match(100.0, 300.0) is None       # avant le début de la vidéo suivie
    assert job_halftime_from_match(5000.0, 0.0, 1800.0) is None  # après la fin de la vidéo suivie


def _render(**ctx):
    env = Environment(loader=FileSystemLoader(ROOT / "templates"))
    env.globals.update(url_for=lambda *a, **k: "/", static_url=lambda *a, **k: "/")
    src = (ROOT / "templates" / "tracking3d_calibrate.html").read_text(encoding="utf-8")
    start = src.index('<input id="t3d-ht"')
    end = src.index("</label>", start) + len("</label>")
    end = src.index("{% endif %}", end) + len("{% endif %}")
    return env.from_string(src[start:end]).render(**ctx)


def test_template_prefills_and_explains_suggestion():
    html = _render(suggested_halftime={"value": 1200.4, "label": "pré-remplie depuis le codage (décalage saisi) — à vérifier"})
    assert 'value="1200"' in html and "à vérifier" in html
    assert "value=" not in _render(suggested_halftime=None)
