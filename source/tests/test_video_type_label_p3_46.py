"""P3-46 : type de vidéo et confiance de la vision en français (« Match complet (probable) · Confiance modérée »)
sur la fiche match, le laboratoire vision, les références et le rapport principal — plus « Full Match Candidate »
ni « confiance MODERATE »."""
from pathlib import Path

from jinja2 import Environment

from services.rating_labels import confidence_label_fr, install_rating_labels, video_type_label

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def test_video_type_labels():
    assert video_type_label("full_match_candidate") == "Match complet (probable)"
    assert video_type_label("partial_or_full_match_candidate") == "Match partiel ou complet (probable)"
    assert video_type_label("unknown") == "Type inconnu"
    assert video_type_label("custom_kind") == "custom kind"
    assert video_type_label(None) == "—"
    assert confidence_label_fr("MODERATE") == "Confiance modérée"


def test_installed_and_used_by_templates():
    env = Environment()
    install_rating_labels(env)
    assert env.from_string("{{ video_type_label(v) }}").render(v="highlights_candidate") == "Résumé / temps forts (probable)"
    for name in ("match_detail.html", "vision.html", "benchmarks.html"):
        src = (TEMPLATES / name).read_text(encoding="utf-8")
        assert "video_type_label(" in src and "video_type|replace('_',' ')|title" not in src, name
    detail = (TEMPLATES / "match_detail.html").read_text(encoding="utf-8")
    assert "confiance {{latest_vision.confidence}}" not in detail
    result = (TEMPLATES / "analysis_result_clean_v2.html").read_text(encoding="utf-8")
    assert 'confiance {{vision.confidence or "non renseignée"}}' not in result
    assert "confidence_label_fr(vision.confidence)" in result
