"""P1-65 : version de la vidéo lue par l'analyse automatique (lectures du tableau, périodes).

Après ajout ou insertion de parties (P2-62/P2-64), l'ancienne analyse automatique décrit une AUTRE vidéo : ses
lectures du tableau (temps vidéo, période, chrono) ne doivent plus dater des événements, contrôler un codage ni un
score tant que la nouvelle analyse n'est pas enregistrée. Module pur (aucune dépendance SQLAlchemy) : testable seul.
"""
from __future__ import annotations

import json
from pathlib import PurePath

SOURCE_KEY = "source_video"


def source_video_name(video_source: str | None, video_path: str | None) -> str:
    """Nom du fichier vidéo importé analysé ; vide pour un lien (YouTube, capture) ou sans vidéo."""
    if (video_source or "") != "upload" or not video_path:
        return ""
    return PurePath(str(video_path).replace("\\", "/")).name


def stamp_summary(summary_json: str | None, name: str) -> str:
    """Ajoute le nom de la vidéo analysée au résumé JSON, sans écraser une valeur déjà posée."""
    try:
        summary = json.loads(summary_json or "{}")
    except (TypeError, ValueError):
        return summary_json or "{}"
    if not isinstance(summary, dict) or not name or summary.get(SOURCE_KEY):
        return summary_json or "{}"
    summary[SOURCE_KEY] = name
    return json.dumps(summary, ensure_ascii=False)


def stale_message(summary: dict | None, video_source: str | None, video_path: str | None) -> str:
    """Message si l'analyse automatique a lu une autre version de la vidéo du match ; vide sinon.

    Analyse ancienne sans nom enregistré : rien n'est affirmé (comportement antérieur conservé).
    """
    analysed = (summary or {}).get(SOURCE_KEY) if isinstance(summary, dict) else ""
    current = source_video_name(video_source, video_path)
    if not analysed or not current or analysed == current:
        return ""
    return ("Lectures du tableau de score faites sur une version antérieure de la vidéo du match (avant ajout ou "
            "insertion de parties) : elles ne servent plus à dater les événements, ni à contrôler le codage ou le "
            "score, tant que l’analyse de la vidéo actuelle n’est pas terminée. Les candidats automatiques affichés "
            "peuvent être décalés. Relancer l’analyse si elle n’est pas en cours.")


def quarantine_stale(automatic: dict, video_source: str | None, video_path: str | None) -> dict:
    """Met de côté lectures et périodes d'une analyse faite sur une autre vidéo (jamais supprimées)."""
    if not isinstance(automatic, dict):
        return automatic
    message = stale_message(automatic.get("summary"), video_source, video_path)
    if not message:
        return automatic
    automatic["stale_source"] = message
    automatic["previous_video"] = {"observations": automatic.get("observations") or [],
                                   "periods": automatic.get("periods") or []}
    automatic["observations"], automatic["periods"] = [], []
    return automatic
