"""P3-32 : titres des médias générés (extraits, images, candidats) en français."""
import pytest

pytest.importorskip("sqlalchemy")

from services.analysis_product import _title  # noqa: E402


def test_media_titles_are_french():
    assert _title("shot_blocked") == "Tir bloqué"
    assert _title("goal") == "But"
    assert _title("goal", "Candidat · ") == "Candidat · But"
    # libellé déjà « à vérifier » : pas de « Candidat · » redondant
    assert _title("goal_candidate", "Candidat · ") == "But candidat (à vérifier)"
    assert _title("") == "Moment à étudier"
