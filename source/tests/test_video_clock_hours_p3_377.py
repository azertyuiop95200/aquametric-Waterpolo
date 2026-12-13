"""P3-377 : au-delà d'une heure de vidéo, l'instant s'affiche « 1:05:10 » et non « 65:10 »."""
import jinja2
from pathlib import Path

from analytics.report import _video_play
from services.unified_timeline import video_clock

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def test_python_clock_hours():
    assert video_clock(3910) == "1:05:10"
    assert video_clock(3910, pad=True) == "1:05:10"
    assert video_clock(65, pad=True) == "01:05"
    assert video_clock(3599, pad=True) == "59:59"


def test_report_play_link_hours_and_part():
    html = _video_play("/v#t=", 3910, parts=[{"index": 1, "offset": 0}, {"index": 2, "offset": 100}])
    assert "▶ 1:05:10" in html and "65:10" not in html
    assert "1:03:30" in html  # instant dans le fichier 2 (3910 - 100)
    assert "▶ 2:05" in _video_play("/v#t=", 125)


def test_template_macro():
    from services.rating_labels import install_rating_labels
    env = jinja2.Environment()
    install_rating_labels(env)  # même environnement que les pages réelles
    t = env.from_string('[{{ vclock(a) }}|{{ vclock(b) }}|{{ vclock(c) }}]')
    assert t.render(a=3910.7, b=65.2, c=None) == "[1:05:10|01:05|00:00]"


def test_templates_no_longer_use_minutes_only_format():
    for name in ("analysis_result_clean_v2.html", "analysis_report_portable.html", "match_analysis_workspace.html"):
        src = (TEMPLATES / name).read_text(encoding="utf-8")
        assert '"%02d:%02d"|format(' not in src, name
        assert "vclock(" in src, name


def test_tactics_link_clock_hours():
    from services.tactics_link import _clock
    assert _clock(3910.4) == "1:05:10"
    assert _clock(125) == "2:05"
    assert _clock(None) == "–"
