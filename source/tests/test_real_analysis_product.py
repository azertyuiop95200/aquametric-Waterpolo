from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _module(app, method, path):
    """Module de la route qui sert réellement l'adresse concrète (P3-101 : résolution réelle, routeurs inclus
    compris, au lieu de l'ordre trompeur de `app.routes`)."""
    from tests.route_resolution import served_module

    return served_module(app, method, path)


def test_real_analysis_routes_precede_legacy_placeholder():
    from main import app

    assert _module(app, "POST", "/matches/1/analysis/start") == "analysis_product_routes"
    for method, path in (("GET", "/matches/1/analysis/result"), ("POST", "/matches/1/analysis/evidence-pack"),
                         ("GET", "/matches/1/analysis/export.zip")):
        assert _module(app, method, path) is not None, path


def test_real_url_create_and_start_precede_framework_only_routes():
    from main import app

    assert _module(app, "POST", "/analysis/url/create") in {"analysis_product_routes", "analysis_input_routes_v3"}
    assert _module(app, "POST", "/matches/1/url-analysis/start") == "analysis_product_routes"


def test_library_served_by_single_premium_implementation():
    """P3-100 (décision) : la bibliothèque servie est la page premium (corrections P1-317, couverture en français,
    requête bornée) ; les enregistrements « ultimate » / « operational », masqués depuis toujours, sont retirés —
    une seule implémentation par adresse, vérifiée par résolution réelle."""
    from main import app

    assert _module(app, "GET", "/analysis-library") == "premium_product_routes"
    assert _module(app, "GET", "/analysis-library/1") == "premium_product_routes"
    library_modules = {
        getattr(getattr(r, "endpoint", None), "__module__", None)
        for r in app.routes if str(getattr(r, "path", "")).startswith("/analysis-library")
    }
    assert not library_modules & {"analysis_library_product_routes", "rapid_analysis_routes"}


def test_youtube_evidence_is_bounded_to_exact_window():
    from services.analysis_product import youtube_segment_embed

    value = youtube_segment_embed("https://www.youtube.com/watch?v=abcdefghijk", 123.4, 131.9)
    assert "/embed/abcdefghijk" in value
    assert "start=123" in value
    assert "end=131" in value


def test_result_template_is_result_first_playable_and_zip_enabled():
    source = (ROOT / "templates" / "analysis_result.html").read_text(encoding="utf-8")
    assert "ULTIMATE MATCH ANALYSIS · RÉSULTATS" in source
    assert "Télécharger le dossier ZIP complet" in source
    assert "SÉQUENCES ANALYSÉES · MAXIMUM" in source
    assert "Générer un maximum de séquences" in source
    assert "PREUVES EXACTES" in source
    assert "Aucune image locale" in source
    assert "analysis_exact" in source
    assert "s.clip_url" in source
    assert "s.segment_embed" in source
    assert "s.screenshot_urls" in source
    assert '_analysis_research_context.html' in source


def test_scoring_patterns_are_visible_and_evidence_first():
    partial = (ROOT / "templates" / "_analysis_scoring_patterns.html").read_text(encoding="utf-8")
    service = (ROOT / "services" / "team_scoring_patterns.py").read_text(encoding="utf-8")
    research_partial = (ROOT / "templates" / "_analysis_research_context.html").read_text(encoding="utf-8")
    assert "COMMENT LES ÉQUIPES MARQUENT · TENDANCES & HABITUDES" in partial
    assert "habitudes observées" in partial
    assert "SÉQUENCES DE BUT VÉRIFIÉES" in partial
    assert "score seul n'est converti en cause tactique" in service
    assert "repeated_routes" in service
    assert "positive_habits" in service
    assert "negative_habits" in service
    assert '_analysis_scoring_patterns.html' in research_partial


def test_library_template_exposes_real_results_and_embedded_replays():
    """P3-102 : vérifié sur la page bibliothèque RÉELLEMENT servie (la page premium), et non plus sur l'ancien gabarit
    « ultimate » jamais rendu. Les replays sont ceux reliés aux matchs semés (`club_data.video_url`) : l'identifiant
    TnZjH0VeCsQ, codé en dur dans l'ancien gabarit sans vérification de correspondance avec la finale U20 USA–ESP, n'est
    volontairement pas exigé."""
    import os
    import uuid
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from main import app

    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p3102-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.get("/analysis-library")
    assert r.status_code == 200
    html = r.text
    assert "FILM ROOM" in html and "Ouvrir le dossier complet" in html
    for video_id in ("pIJu8tQT7-I", "bF-Am10VtF4"):
        assert f"/embed/{video_id}" in html, video_id
    assert "TnZjH0VeCsQ" not in html


def test_zip_contract_contains_all_analysis_folders_and_deep_manifest():
    source = (ROOT / "services" / "analysis_product.py").read_text(encoding="utf-8")
    for folder in (
        "01_report/report.html",
        "01_report/analysis.json",
        "02_kpis/{side}_kpis.csv",
        "03_events/events.csv",
        "04_sequences/auto_candidates.csv",
        "04_sequences/tactical_sequences.json",
        "05_evidence/evidence_index.csv",
        "05_evidence/external_segments.csv",
        "06_sources/evidence_contract.json",
        "06_sources/public_reference.json",
    ):
        assert folder in source
    assert "Les extraits proviennent uniquement des pixels fournis par l'utilisateur" in source

    deep = (ROOT / "services" / "deep_analysis_sequences.py").read_text(encoding="utf-8")
    assert "sequence_manifest.csv" in deep
    assert "sequence_manifest.json" in deep
    assert "max_total: int = 72" in deep
    assert '"vision_peak"' in deep
    assert '"active_window"' in deep

    research = (ROOT / "services" / "analysis_research_context.py").read_text(encoding="utf-8")
    assert "research_context.json" in research
    assert "official_reference_catalog.json" in research
    assert "team_roster.csv" in research
    assert "related_fixtures.csv" in research

    scoring = (ROOT / "services" / "team_scoring_patterns.py").read_text(encoding="utf-8")
    assert "scoring_patterns.json" in scoring
    assert "scoring_sequences.csv" in scoring
    assert "team_habits.csv" in scoring


def test_export_route_materializes_every_catalogued_local_clip_before_zip():
    source = (ROOT / "analysis_product_routes.py").read_text(encoding="utf-8")
    assert "max_targets=72, max_clips=72" in source
    assert "max_image_targets=72" in source
    assert "append_sequence_manifest" in source
    assert "append_research_to_zip" in source
    assert "append_scoring_patterns_to_zip" in source


def test_complete_runner_doubles_visual_density_and_maxes_ocr():
    source = (ROOT / "services" / "complete_analysis_runner.py").read_text(encoding="utf-8")
    assert "visual_samples=360" in source
    assert "ocr_samples=96" in source
    assert "max_candidates=28" in source


def test_scoreboard_candidates_are_focused_inside_score_change_window():
    source = (ROOT / "services" / "autonomous_engine.py").read_text(encoding="utf-8")
    assert "_best_visual_focus" in source
    assert "bracket_start_second" in source
    assert "visual_focus_second" in source
    assert "score_change_window" in source
