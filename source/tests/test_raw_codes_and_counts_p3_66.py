"""P3-66 : parcours d'un match en 2 parties vidéo — « Confiance LOW » sur les extraits de la page du match,
« 0 lectures du tableau de score », badges de version interne (« rating-v2 » alors que le moteur est rating-v3,
« rapid-autonomy-v1 »)."""
import os
import pathlib

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from services.rating_labels import media_note_label

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_stored_notes_with_raw_confidence_are_translated():
    note = "Forte activité visuelle détectée. · Confiance LOW. Candidat automatique, non promu en fait confirmé."
    assert media_note_label(note) == ("Forte activité visuelle détectée. · Confiance faible. "
                                      "Candidat automatique, non promu en fait confirmé.")
    assert media_note_label("Confiance HIGH CONFIDENCE") == "Confiance élevée"
    assert media_note_label("Confiance MEDIUM.") == "Confiance moyenne."
    # Texte libre non touché (pas de mot entier en majuscules reconnu).
    assert media_note_label("Confiance LOWER que prévu") == "Confiance LOWER que prévu"
    assert media_note_label(None) == ""


def test_new_candidate_notes_written_in_french():
    src = (ROOT / "services/analysis_product.py").read_text(encoding="utf-8")
    assert "Confiance {candidate.confidence_label}" not in src
    assert "confidence_label_fr(candidate.confidence_label)" in src


def test_run_messages_agree_in_number():
    for name in ("rapid_match_analysis.py", "mosaic_match_analysis.py"):
        src = (ROOT / "services" / name).read_text(encoding="utf-8")
        assert "{len(observations)} lectures" not in src, name
        assert "nb(len(observations), 'lecture', 'lectures')" in src, name
    from services.accords import nb
    assert nb(0, "lecture", "lectures") == "0 lecture" and nb(3, "lecture", "lectures") == "3 lectures"


def test_no_internal_engine_version_badges_in_match_pages():
    for name in ("match_detail.html", "match_intelligence.html", "autonomy.html", "player_detail.html"):
        html = (ROOT / "templates" / name).read_text(encoding="utf-8")
        assert "rating-v2" not in html and ">rating-v3" not in html and "engine_version" not in html, name


def test_unified_timeline_and_coverage_counts_agree():
    from jinja2 import Environment
    from services.rating_labels import install_rating_labels
    env = Environment()
    install_rating_labels(env)
    src = (ROOT / "templates/analysis_result_clean_v2.html").read_text(encoding="utf-8")
    line = next(x for x in src.splitlines() if "Chronologie unifiée :" in x)
    summary = line[line.index("Chronologie"):line.index("</summary>")]
    out = env.from_string(summary).render(ut={"total": 1, "counts": {"codé": 0, "vérifié": 1, "candidat à vérifier": 0},
                                              "truncated": False, "rows": []})
    assert out == "Chronologie unifiée : 1 ligne (0 codée · 1 vérifiée · 0 candidat à vérifier)"
    out = env.from_string(summary).render(ut={"total": 5, "counts": {"codé": 2, "vérifié": 0, "candidat à vérifier": 3},
                                              "truncated": False, "rows": []})
    assert out == "Chronologie unifiée : 5 lignes (2 codées · 0 vérifiée · 3 candidats à vérifier)"
    assert "</strong> événements confirmés ·" not in src
