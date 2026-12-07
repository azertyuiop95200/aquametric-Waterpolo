"""P2-154 : évaluation des joueuses affichée en français, clés internes inchangées."""
from types import SimpleNamespace

from services.rating_labels import (
    DIMENSION_LABELS, confidence_label_fr, dimension_label, rating_band_label, role_label,
)
from services.ratings import DIMENSIONS, build_detailed_evaluation


def _ev(kind):
    return SimpleNamespace(event_type=kind, confidence="CONFIRMED", context_meta=None)


def test_toutes_les_dimensions_ont_un_libelle_francais():
    for d in DIMENSIONS:
        assert d in DIMENSION_LABELS
    assert dimension_label("attack") == "Attaque" and dimension_label("decision") == "Prise de décision"
    assert dimension_label("physical") == "Physique"
    assert dimension_label("inconnue_x") == "Inconnue x"


def test_confiance_et_bande_traduites_valeur_inconnue_conservee():
    assert confidence_label_fr("INSUFFICIENT DATA") == "Données insuffisantes"
    assert confidence_label_fr("LOW SAMPLE") == "Échantillon faible"
    assert confidence_label_fr("CONFIRMED") == "Confirmé"
    assert confidence_label_fr("ÉLEVÉE") == "ÉLEVÉE"
    assert confidence_label_fr("") == "—"
    assert rating_band_label("UNRATED") == "Non évaluée"


def test_poste_traduit_sans_deduction():
    assert role_label("AI to infer") == "Poste à confirmer"
    assert role_label("Goalkeeper") == "Gardienne"
    assert role_label("Ailière gauche") == "Ailière gauche"
    assert role_label("") == "Poste non renseigné"


def test_evaluation_textes_francais_et_cles_stables():
    empty = build_detailed_evaluation([])
    assert empty["confidence_label"] == "INSUFFICIENT DATA"
    assert "n'invente pas" in empty["summary"]
    assert empty["physical_note"].startswith("Non évaluée")

    one = build_detailed_evaluation([_ev("foul")])
    assert "1 action vérifiée ou taguée, 1 type d'action" in one["summary"]
    assert one["improvements"] == [
        "Revoir 1 action négative taguée ; l'échantillon est trop restreint pour une recommandation plus précise."
    ]

    many = build_detailed_evaluation([_ev("goal"), _ev("goal"), _ev("assist"), _ev("turnover"), _ev("bad_pass")])
    assert "5 actions vérifiées ou taguées, 4 types d'action" in many["summary"]
    assert any(s.startswith("Attaque : dimension appuyée") for s in many["strengths"])
    assert all("(s)" not in s for s in many["strengths"] + many["improvements"] + [many["summary"]])
    assert set(many["dimensions"]) == set(DIMENSIONS)
