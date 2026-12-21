"""P3-40 : global Jinja ``dec()`` — décimales visibles à la française (« 12,5 s ») dans le rapport principal
(actions vidéo, lectures du tableau, périodes, séquences), la page vision et l'export HTML."""
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from services.rating_labels import dec, install_rating_labels

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "templates"
FIXED = (
    "analysis_video_actions.html",
    "analysis_scoreboard_evidence.html",
    "analysis_result_clean_v2.html",
    "vision.html",
)


def test_dec_formats():
    assert dec(None) == "—"
    assert dec("") == "—"
    assert dec("abc") == "—"
    assert dec(float("nan")) == "—"
    assert dec(12.5) == "12,5"
    assert dec(12.25) == "12,3"
    assert dec(3) == "3,0"
    assert dec(-0.04) == "0,0"
    assert dec(-1.25) == "-1,3"
    assert dec(0.855, 2) == "0,86"
    assert dec(7.5, 0) == "8"


def test_dec_installed_globally():
    env = Environment()
    install_rating_labels(env)
    assert env.from_string("{{ dec(x) }} s").render(x=12.46) == "12,5 s"


def test_visible_decimals_no_longer_dotted():
    """Plus de « '%.1f'|format(x) }} s » ni de « |round(1) }} s » visibles ; les liens #t= gardent le point."""
    visible = re.compile(r"""(\|format\([^)]*\)\s*\}\}|\|round\(\d\)\s*\}\})\s*(s\b|i/s|–)""")
    for name in FIXED:
        src = (TEMPLATES / name).read_text(encoding="utf-8")
        assert not visible.search(src), name


def test_video_actions_render_french_decimals():
    """Fragment inclus aussi par des environnements Jinja sans globals : format inline, pas dec()."""
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape())
    actions = {
        "completed": 1, "total": 2, "processed_seconds": 12.5, "duration_seconds": 30.4,
        "coverage_percent": 41, "out_of_play_seconds": 0,
        "segments": [{"start": 0.0, "end": 12.5, "status": "complete", "summary": "ok"}],
        "families": [],
    }
    html = env.get_template("analysis_video_actions.html").render(actions=actions, snapshot={"video_actions": actions})
    assert "12,5 s sur 30,4 s" in html
    assert "0,0–12,5 s" in html
    assert "12.5 s" not in html


def test_scoreboard_fragment_renders_without_globals():
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape())
    snapshot = {"automatic": {"observations": [{"second": 432.5, "raw_text": "Q1 7:20 1-0", "ocr_confidence": 0.9}],
                              "periods": [], "candidates": []},
                "diagnostics": {"outcome": "partial", "message": "m", "observations": 1, "goal_candidates": 0,
                                "verified_events": 0, "latest_repeated_score": {"left": 1, "right": 0, "second": 432.5}}}
    html = env.get_template("analysis_scoreboard_evidence.html").render(snapshot=snapshot)
    assert "432,5 s" in html and "432.5 s" not in html


def test_portable_duration_and_coverage_french():
    """P3-45 : durée Vision du rapport portable et couverture des actions vidéo à la virgule."""
    portable = (TEMPLATES / "analysis_report_portable.html").read_text(encoding="utf-8")
    assert "{{snapshot.vision.duration_seconds}}" not in portable
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape())
    actions = {"completed": 1, "total": 1, "processed_seconds": 10.0, "duration_seconds": 24.0,
               "coverage_percent": 41.7, "out_of_play_seconds": 0, "segments": [], "families": []}
    html = env.get_template("analysis_video_actions.html").render(actions=actions, snapshot={"video_actions": actions})
    assert "41,7 % de durée traitée" in html
