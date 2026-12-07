"""Libellés français de l'évaluation des joueuses (rating-v3, P2-154).

Les clés internes (dimensions « attack », niveaux de confiance « LOW SAMPLE »…) restent stables
pour les exports et les tests ; seuls les libellés affichés sont traduits.
"""

DIMENSION_LABELS = {
    "attack": "Attaque",
    "defence": "Défense",
    "decision": "Prise de décision",
    "tactics": "Tactique",
    "transition": "Transition",
    "discipline": "Discipline",
    "technique": "Technique",
    "impact": "Impact",
    "physical": "Physique",
}

CONFIDENCE_LABELS = {
    "INSUFFICIENT DATA": "Données insuffisantes",
    "LOW SAMPLE": "Échantillon faible",
    "PRELIMINARY": "Préliminaire",
    "MODERATE": "Confiance modérée",
    "STRONG": "Confiance solide",
    "HIGH": "Confiance élevée",
    "HIGH CONFIDENCE": "Confiance élevée",
    "MEDIUM": "Confiance moyenne",
    "LOW": "Confiance faible",
    "CONFIRMED": "Confirmé",
    "VERIFIED": "Vérifié",
    "CANDIDATE": "Candidat à vérifier",
}

RATING_BAND_LABELS = {
    "UNRATED": "Non évaluée",
    "PROVISIONAL": "Provisoire",
    "OUTSTANDING MATCH EVIDENCE": "Match remarquable",
    "STRONG MATCH EVIDENCE": "Très bon match",
    "POSITIVE MATCH EVIDENCE": "Match positif",
    "BALANCED / MIXED": "Match équilibré / mitigé",
    "NEGATIVE MATCH EVIDENCE": "Match difficile",
}

ROLE_LABELS = {
    "goalkeeper": "Gardienne",
    "keeper": "Gardienne",
    "centre": "Pointe",
    "center": "Pointe",
    "centre forward": "Pointe",
    "center forward": "Pointe",
    "centre back": "Défenseure de pointe",
    "center back": "Défenseure de pointe",
    "defender": "Défenseure",
    "wing": "Ailière",
    "driver": "Joueuse de champ",
    "field player": "Joueuse de champ",
    "field": "Joueuse de champ",
    "utility": "Polyvalente",
    "flat": "Joueuse de champ",
    "point": "Arrière",
    "ai to infer": "Poste à confirmer",
}


CATEGORY_LABELS = {"Women": "Féminin", "Men": "Masculin", "Mixed/Other": "Mixte / autre"}


def category_label(value) -> str:
    """Catégorie affichée (valeur enregistrée « Women » / « Men » inchangée)."""
    raw = str(value or "").strip()
    return CATEGORY_LABELS.get(raw) or raw or "—"


def _readable(key: str) -> str:
    return key.replace("_", " ").strip().capitalize()


def dimension_label(value) -> str:
    key = str(value or "")
    return DIMENSION_LABELS.get(key.lower()) or _readable(key) or "—"


def confidence_label_fr(value) -> str:
    """Niveau de confiance affiché ; une valeur déjà française ou inconnue est rendue telle quelle."""
    key = str(value or "").strip()
    return CONFIDENCE_LABELS.get(key.upper()) or key or "—"


def rating_band_label(value) -> str:
    key = str(value or "").strip()
    return RATING_BAND_LABELS.get(key.upper()) or key or "—"


def role_label(value) -> str:
    """Poste affiché ; un poste saisi en français ou inconnu reste tel quel (aucune déduction)."""
    raw = str(value or "").strip()
    if not raw:
        return "Poste non renseigné"
    return ROLE_LABELS.get(raw.lower().replace("-", " ").replace("_", " ")) or raw


def install_rating_labels(env) -> None:
    """Rend les libellés disponibles dans tous les gabarits d'un environnement Jinja."""
    env.globals.update(
        dimension_label=dimension_label,
        confidence_label_fr=confidence_label_fr,
        rating_band_label=rating_band_label,
        role_label=role_label,
        category_label=category_label,
    )
    try:
        from services.event_labels import event_label, phase_label
        env.globals.setdefault("event_label", event_label)
        env.globals.setdefault("phase_label", phase_label)
    except Exception:  # pragma: no cover - libellés d'événements optionnels
        pass
