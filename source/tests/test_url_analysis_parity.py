from pathlib import Path

from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[1]


def test_url_analysis_routes_are_installed_on_fastapi_app():
    from main import app
    from tests.route_resolution import served_route  # P3-101 : adresse réellement servie, pas seulement listée

    for method, path in (("POST", "/analysis/url/create"), ("POST", "/matches/1/url-analysis/start"),
                         ("POST", "/matches/1/url-analysis/events"), ("GET", "/matches/1/url-analysis")):
        assert served_route(app, method, path) is not None, path


def test_new_analysis_page_exposes_direct_url_analysis_action():
    html = (ROOT / "templates" / "match_new.html").read_text(encoding="utf-8")
    assert 'formaction="/analysis/url/create"' in html
    assert "Analyser directement depuis l'URL" in html
    assert "même minimum Ultimate Analyst" in html


def test_existing_remote_match_gets_ultimate_url_entry():
    js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    assert "addUrlAnalysisEntry" in js
    assert "/url-analysis/start" in js
    assert "Analyser l’URL · Ultimate Analyst" in js


def test_url_result_contains_minimum_ultimate_contract_and_structured_tagging():
    html = (ROOT / "templates" / "url_analysis.html").read_text(encoding="utf-8")
    for needle in [
        "MINIMUM GARANTI", "Tir, passe, possession", "PERTES DE POSSESSION",
        "TRANSITION", "QUALITATIF COACH", "JOUEUSE PAR JOUEUSE",
        "Data Coverage", "Readiness",
    ]:
        assert needle in html
    assert 'action="/matches/{{match.id}}/url-analysis/events"' in html
    for field in ["period", "possession", "zone", "pressure", "decision", "cause", "pass_type", "shot_type", "hand", "distance_m", "shot_speed_kmh", "release_time_s"]:
        assert f'name="{field}"' in html
    assert "AquaMetric ne copie pas la vidéo tierce" in html


def test_url_template_compiles():
    env = Environment(loader=FileSystemLoader(ROOT / "templates"))
    env.get_template("url_analysis.html")


def test_url_route_uses_same_ultimate_engine_as_uploaded_analysis():
    src = (ROOT / "url_analysis_routes.py").read_text(encoding="utf-8")
    assert "ultimate_match_report(match)" in src
    assert "team_performance_report(match)" in src
    assert "ultimate_event_report(events" in src
    assert "framework_ready" in src
    assert "Third-party pixels are not copied" in src
    assert "manual_url_review" in src
