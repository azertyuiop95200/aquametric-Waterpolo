"""Libellés français de l'évaluation des joueuses (rating-v3, P2-154).

Les clés internes (dimensions « attack », niveaux de confiance « LOW SAMPLE »…) restent stables
pour les exports et les tests ; seuls les libellés affichés sont traduits.
"""

import re

from services.accords import nb as _nb, pl as _pl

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
    "AUTOMATIC": "Automatique, à vérifier",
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
    "role to confirm": "Poste à confirmer",
    "senior international": "Internationale senior",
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


_NOTE_CONFIDENCE = re.compile(r"\bConfiance (" + "|".join(
    sorted((k for k in CONFIDENCE_LABELS if k.isupper()), key=len, reverse=True)) + r")\b")


def media_note_label(note) -> str:
    """Note d'extrait déjà enregistrée : « Confiance LOW » (code brut des anciennes analyses) → « Confiance faible »."""
    text = str(note or "")
    return _NOTE_CONFIDENCE.sub(lambda m: confidence_label_fr(m.group(1)), text)


def rating_band_label(value) -> str:
    key = str(value or "").strip()
    return RATING_BAND_LABELS.get(key.upper()) or key or "—"


def role_label(value) -> str:
    """Poste affiché ; un poste saisi en français ou inconnu reste tel quel (aucune déduction)."""
    raw = str(value or "").strip()
    if not raw:
        return "Poste non renseigné"
    return ROLE_LABELS.get(raw.lower().replace("-", " ").replace("_", " ")) or raw


# --- Dossier joueuse / mercato (P2-164) -------------------------------------------------
METRIC_GROUP_LABELS = {
    "Creation": "Création", "Finishing": "Finition", "Duels & centre play": "Duels et jeu au poste",
    "Defence": "Défense", "Transition": "Transition", "Goalkeeper": "Gardienne",
}

METRIC_LABELS = {
    "action_created": "actions créées", "assists": "passes décisives", "key_passes": "passes clés",
    "passes_complete": "passes réussies", "touches": "ballons touchés", "centre_touches": "ballons au poste",
    "exclusions_earned": "exclusions provoquées", "goals": "buts", "shots": "tirs",
    "shot_efficiency": "efficacité au tir", "shots_on_target": "tirs cadrés", "blocked_shots": "tirs contrés",
    "penalties_earned": "penaltys provoqués", "penalties_scored": "penaltys marqués", "duels_won": "duels gagnés",
    "duels_lost": "duels perdus", "centre_entries_received": "ballons reçus au poste",
    "turnovers_under_pressure": "pertes sous pression", "steals": "interceptions", "blocks": "contres",
    "rebounds": "rebonds", "fouls": "fautes", "exclusions_committed": "exclusions subies",
    "duels_won_defence": "duels défensifs gagnés", "shot_contests": "tirs contestés", "sprints": "sprints",
    "fast_recovery": "replis rapides", "late_recovery": "replis tardifs",
    "transition_involvement": "implication en transition", "distance_m": "distance (m)",
    "avg_swim_speed": "vitesse de nage moyenne", "max_swim_speed": "vitesse de nage maximale", "saves": "arrêts",
    "save_efficiency": "efficacité aux arrêts", "shots_on_goal_received": "tirs cadrés reçus",
    "distribution_complete": "relances réussies", "distribution_lost": "relances perdues",
    "restart_time": "temps de relance", "shots_off_target": "tirs non cadrés", "recoveries": "récupérations",
    "bad_passes": "mauvaises passes", "turnovers": "pertes de balle", "matches": "matchs",
    "minutes": "minutes", "penalties": "penaltys", "exclusions": "exclusions",
}

ZONE_LABELS = {
    "upper left": "haut gauche", "upper centre": "haut centre", "upper right": "haut droite",
    "middle left": "milieu gauche", "centre": "centre", "middle right": "milieu droite",
    "low left": "bas gauche", "low centre": "bas centre", "low right": "bas droite",
    "left": "gauche", "right": "droite", "center": "centre", "middle": "milieu",
}

EVIDENCE_LABELS = {
    "federation_official": "fédération (officiel)", "world_aquatics_official": "World Aquatics (officiel)",
    "official": "officiel", "club_official": "club (officiel)", "media_direct_interview": "entretien média direct",
    "media": "média", "discovery": "découverte", "official_tournament_report": "rapport officiel de tournoi",
    "official_report": "rapport officiel", "audit_fixture": "jeu de test", "video": "vidéo", "manual": "saisie manuelle",
    "completed_official_scouting": "repérage officiel terminé", "partial_current_media_pending_ffn": "partiel (médias), FFN en attente",
    "official_tournament_evidence": "preuve officielle de tournoi", "media_confirmed_transfer": "transfert confirmé par les médias",
    "match_results_only": "résultats seulement", "match_evidence_only": "preuves de match seulement",
    "france_history": "historique France", "current_media_direct_pending_ffn": "médias directs, FFN en attente",
    "confirmed": "confirmé", "reported": "annoncé", "rumour": "rumeur", "superseded": "remplacé",
    "signing": "arrivée", "departure": "départ", "roster": "effectif", "senior": "senior", "junior": "junior",
    "youth": "jeunes", "research_required": "recherche nécessaire", "fuller public stat line": "ligne statistique publique complète",
    "multi-stat public evidence": "plusieurs statistiques publiques", "single-stat public evidence": "une seule statistique publique",
    "official lineup presence only": "présence sur la feuille officielle seulement", "roster_refresh_required": "effectif à actualiser", "roster_only": "effectif seulement",
    "performance_stats": "statistiques individuelles", "official_lineups": "compositions officielles",
    # Statuts du simulateur (`services/simulation.py`).
    "provisional": "données provisoires", "partial_current": "effectif actuel partiel",
    "confirmed_heavy": "données confirmées abondantes", "partial_public": "données publiques partielles",
    # Statuts des dossiers entraîneurs (`intelligence_models.CoachIntelligenceProfile`).
    "historical_confirmed": "historique confirmé", "federation_official_current": "fédération (officiel), saison en cours",
    "historical_club_official_pending_current_season_confirmation": "club (officiel), historique ; saison en cours à confirmer",
}


def metric_label(value) -> str:
    key = str(value or "").strip()
    return METRIC_LABELS.get(key.lower()) or key.replace("_", " ") or "—"


def metric_group_label(value) -> str:
    key = str(value or "").strip()
    return METRIC_GROUP_LABELS.get(key) or key


def zone_label(value) -> str:
    """Zone de but ou côté de tir ; une valeur inconnue reste lisible telle quelle."""
    key = str(value or "").strip().replace("_", " ")
    return ZONE_LABELS.get(key.lower()) or key or "—"


def evidence_label(value) -> str:
    """Niveau de source / statut / type de signal ; inconnu = valeur lisible d'origine (aucune déduction)."""
    key = str(value or "").strip()
    return EVIDENCE_LABELS.get(key.lower()) or key.replace("_", " ") or "—"


RUN_STATUS_LABELS = {
    "queued": "en attente", "running": "en cours", "analysis_running": "analyse en cours",
    "complete": "terminé", "completed": "terminé", "done": "terminé", "analysis_ready": "analyse prête",
    "baseline_complete": "pré-analyse terminée", "baseline_scanned": "pré-analyse effectuée",
    "autonomy_scanned": "analyse automatique effectuée", "failed": "échec", "analysis_failed": "échec de l'analyse",
    "partial": "partiel", "local_video_required": "vidéo locale nécessaire", "cancelled": "annulé",
    "rapid_analysis_complete": "analyse rapide terminée", "analysis_partial": "analyse partielle",
    "analysis_queued": "analyse en attente", "no_video": "aucune vidéo", "framework_ready": "cadre prêt",
}

# P3-65 : extraits d'étude de la page du match (« vision_peak · screenshot », « analysis_deep_automatic_focus »).
MEDIA_KIND_LABELS = {
    "verified": "Événement vérifié", "automatic": "Candidat automatique (à vérifier)", "tactical": "Séquence tactique",
    "vision_peak": "Pic d'activité visuelle", "active_window": "Fenêtre d'activité", "action": "Action",
    "tactic": "Tactique", "vision": "Vision",
}
MEDIA_TYPE_LABELS = {"screenshot": "image", "clip": "extrait vidéo", "bookmark": "repère"}
MEDIA_SOURCE_LABELS = {
    "analysis_exact_candidate": "candidat de l'analyse (à vérifier)", "analysis_exact_event": "événement de l'analyse",
    "analysis_exact_event_url": "événement de l'analyse (lien)", "tactical_engine": "moteur tactique",
    "video_action_model": "modèle d'actions vidéo (à vérifier)", "vision_active_window": "fenêtre d'activité visuelle",
    "vision_sample": "échantillon visuel", "manual": "saisie manuelle",
}
_DEEP_MARKERS = {"pre": "2 s avant", "focus": "à l'instant", "post": "2 s après"}


def media_kind_label(kind, artifact_type=None) -> str:
    """« Pic d'activité visuelle · image » ; inconnu = valeur lisible d'origine (aucune déduction)."""
    k = str(kind or "").strip()
    out = MEDIA_KIND_LABELS.get(k.lower()) or k.replace("_", " ")
    t = str(artifact_type or "").strip()
    if t:
        out = f"{out} · {MEDIA_TYPE_LABELS.get(t.lower()) or t.replace('_', ' ')}" if out else t
    return out or "—"


def media_source_label(source) -> str:
    """Origine d'un extrait : « analyse approfondie · pic d'activité visuelle · 2 s avant »."""
    s = str(source or "").strip()
    if s.lower() in MEDIA_SOURCE_LABELS:
        return MEDIA_SOURCE_LABELS[s.lower()]
    if s.startswith("analysis_deep_"):
        rest = s[len("analysis_deep_"):]
        marker = ""
        for key, label in _DEEP_MARKERS.items():
            if rest.endswith("_" + key):
                rest, marker = rest[:-len(key) - 1], label
                break
        kind = MEDIA_KIND_LABELS.get(rest)
        kind = kind[0].lower() + kind[1:] if kind else rest.replace("_", " ")
        return " · ".join(x for x in ("analyse approfondie", kind, marker) if x)
    return s.replace("_", " ") or "—"


def run_status_label(value) -> str:
    """Statut d'un passage d'analyse ; inconnu = valeur lisible d'origine."""
    key = str(value or "").strip()
    return RUN_STATUS_LABELS.get(key.lower()) or key.replace("_", " ") or "—"


def pct(value, decimals=None) -> str:
    """Pourcentage affiché à la française (P3-37) : « 13 % », « 33,3 % », « — » si absent.

    Sans ``decimals`` : un entier reste entier, sinon une décimale. Arrondi moitié vers le haut
    (``analytics.rounding``), comme le rapport statistique ; jamais « —% ».
    """
    if value is None or value == "":
        return "—"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "—"
    if v != v or v in (float("inf"), float("-inf")):
        return "—"
    import math
    if decimals is None:
        decimals = 0 if abs(v - round(v)) < 1e-9 else 1
    if decimals <= 0:
        from analytics.rounding import half_up
        return f"{half_up(v)} %"
    factor = 10 ** int(decimals)
    v = math.floor(v * factor + 0.5 + 1e-9) / factor
    return f"{v:.{int(decimals)}f}".replace(".", ",") + " %"


VIDEO_TYPE_LABELS = {
    "short_clip_candidate": "Extrait court (probable)",
    "highlights_candidate": "Résumé / temps forts (probable)",
    "full_match_candidate": "Match complet (probable)",
    "partial_or_full_match_candidate": "Match partiel ou complet (probable)",
    "still_video_candidate": "Vidéo figée (aucun mouvement mesurable)",
    "unknown": "Type inconnu",
}


def video_type_label(value) -> str:
    """Type de vidéo estimé par la vision (P3-46) ; code inconnu = lisible, jamais « Full Match Candidate »."""
    key = str(value or "").strip()
    return VIDEO_TYPE_LABELS.get(key.lower()) or key.replace("_", " ") or "—"


def dec(value, decimals=1) -> str:
    """Nombre décimal à la française (P3-40) : « 12,5 », « — » si absent ou non numérique.

    Arrondi moitié vers le haut, comme ``pct()`` et le rapport statistique ; « -0,0 » écrit « 0,0 ».
    """
    if value is None or value == "":
        return "—"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "—"
    if v != v or v in (float("inf"), float("-inf")):
        return "—"
    import math
    d = max(0, int(decimals))
    factor = 10 ** d
    sign = -1 if v < 0 else 1
    v = sign * math.floor(abs(v) * factor + 0.5 + 1e-9) / factor
    if v == 0:
        v = 0.0
    return f"{v:.{d}f}".replace(".", ",")


def date_fr(value) -> str:
    """Date affichée à la française (passage 188) : « 2026-12-05 » -> « 05/12/2026 » ; autre texte gardé tel quel
    (date saisie librement, « J3 », vide)."""
    text = str(value or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?", text)
    if not m:
        return text
    y, mo, d, h, mi = m.groups()
    return f"{d}/{mo}/{y}" + (f" {h}:{mi}" if h else "")


def heure_fr(value, with_time=True) -> str:
    """P2-424 : horodatage enregistré par le serveur (UTC, souvent sans fuseau dans la base) affiché à l'heure de Paris
    (« 14/12/2026 19:40 » pour 18:40 UTC en hiver, 20:40 en été). Sans base de fuseaux sur le serveur : heure UTC
    écrite « UTC » (jamais une heure fausse sans le dire). Vide / non daté : « »."""
    from datetime import datetime, timezone
    if not isinstance(value, datetime):
        return ""
    dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        local, suffix = dt.astimezone(ZoneInfo("Europe/Paris")), ""
    except Exception:  # base de fuseaux absente
        local, suffix = dt.astimezone(timezone.utc), " UTC"
    return local.strftime("%d/%m/%Y %H:%M") + suffix if with_time else local.strftime("%d/%m/%Y")


def vclock(seconds) -> str:
    """P3-377 : instant vidéo « mm:ss », « h:mm:ss » dès une heure de vidéo (plus de « 65:10 »)."""
    try:
        t = max(0, int(float(seconds or 0)))
    except (TypeError, ValueError):
        t = 0
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60:02d}:{t % 60:02d}"


def install_rating_labels(env) -> None:
    """Rend les libellés disponibles dans tous les gabarits d'un environnement Jinja."""
    env.globals.update(
        dimension_label=dimension_label,
        confidence_label_fr=confidence_label_fr,
        rating_band_label=rating_band_label,
        role_label=role_label,
        category_label=category_label,
        metric_label=metric_label,
        metric_group_label=metric_group_label,
        zone_label=zone_label,
        evidence_label=evidence_label,
        run_status_label=run_status_label,
        nb=_nb,
        pl=_pl,
        pct=pct,
        vclock=vclock,
        dec=dec,
        video_type_label=video_type_label,
        date_fr=date_fr,
        heure_fr=heure_fr,
    )
    try:
        from services.event_labels import event_label, phase_label
        env.globals.setdefault("event_label", event_label)
        env.globals.setdefault("phase_label", phase_label)
    except Exception:  # pragma: no cover - libellés d'événements optionnels
        pass
