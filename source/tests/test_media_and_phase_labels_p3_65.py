"""P3-65 : page du match et analyse tactique — codes internes affichés bruts (« vision_peak · screenshot »,
« analysis_deep_automatic_focus », « rapid_analysis_complete », badge « power_play »)."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from services.rating_labels import media_kind_label, media_source_label, run_status_label


def test_media_labels():
    assert media_kind_label("vision_peak", "screenshot") == "Pic d'activité visuelle · image"
    assert media_kind_label("automatic", "clip") == "Candidat automatique (à vérifier) · extrait vidéo"
    assert media_source_label("analysis_deep_vision_peak_pre") == "analyse approfondie · pic d'activité visuelle · 2 s avant"
    assert media_source_label("analysis_deep_automatic_focus") == \
        "analyse approfondie · candidat automatique (à vérifier) · à l'instant"
    assert media_source_label("analysis_exact_candidate") == "candidat de l'analyse (à vérifier)"
    # Valeur inconnue : lisible, jamais inventée.
    assert media_kind_label("nouveau_type", "gif") == "nouveau type · gif"
    assert media_source_label("autre_source") == "autre source"
    assert run_status_label("rapid_analysis_complete") == "analyse rapide terminée"


def test_tactics_page_has_no_raw_phase_codes():
    from fastapi.testclient import TestClient
    from main import app

    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p365-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/matches", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                      "video_url": "https://www.youtube.com/watch?v=AAAAAAAAAAA"}, follow_redirects=False)
    import re
    match_id = int(re.search(r"/matches/(\d+)", r.headers["location"]).group(1))
    html = client.get(f"/matches/{match_id}/tactics").text
    for raw in (">power_play<", ">penalty_kill<", ">even_attack<", ">defensive_recovery<"):
        assert raw not in html, raw
    assert "Supériorité" in html


def test_deep_sequence_titles_are_french():
    from services.deep_analysis_sequences import _label, _phase_label
    assert _label("unclassified_action_candidate") == "Action non classée candidate (à vérifier)"
    assert _label("goal") == "But"
    assert _phase_label("power_play") == "Supériorité (6c5)"


def test_candidate_titles_without_redundant_prefix():
    from services.deep_analysis_sequences import _candidate_title
    assert _candidate_title("goal") == "Candidat · But"
    assert _candidate_title("unclassified_action_candidate") == "Action non classée candidate (à vérifier)"
