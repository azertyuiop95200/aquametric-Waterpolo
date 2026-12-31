"""Limites des analyses automatiques affichées en français (P3-43).

Plusieurs moteurs historiques (capture accélérée, images capturées, passage rapide) enregistrent leurs limites
en anglais dans ``limitations_json``. Le rapport les traduit à l'affichage — y compris pour les analyses déjà
enregistrées — sans changer leur sens : ce sont des limites, jamais des résultats. Texte inconnu = inchangé.
"""
from __future__ import annotations

import re

LIMITATIONS_FR = {
    "A cap number is not a player identity: opposing teams and even players on the same friendly-match roster may share a number; individual attribution requires side + visual track/player resolution.":
        "Un numéro de bonnet n'est pas une identité : deux équipes, voire deux joueuses d'une même feuille de match amical, peuvent porter le même numéro ; l'attribution individuelle exige le côté et un suivi visuel de la joueuse.",
    "All unavailable match statistics stay visibly unavailable instead of being filled with synthetic values.":
        "Les statistiques indisponibles restent affichées comme non mesurées, jamais remplacées par des valeurs inventées.",
    "Automatic output is candidate evidence until cross-validated; it never replaces official truth.":
        "Les résultats automatiques restent des candidats à vérifier tant qu'ils ne sont pas recoupés ; ils ne remplacent jamais les données officielles.",
    "Browser ingest used 2× playback; timestamps and durations shown by AquaMetric are remapped to the original replay timeline.":
        "Capture lue en vitesse ×2 dans le navigateur : les instants et durées affichés sont recalés sur la durée réelle de la vidéo.",
    "Automatic output remains candidate evidence until cross-validated.":
        "Les résultats automatiques restent des candidats à vérifier tant qu'ils ne sont pas recoupés.",
    "Fast finalization reuses actual retained browser pixels and does not synthesize missing events.":
        "La finalisation rapide réutilise les images réellement capturées et n'invente aucun événement manquant.",
    "Fields unsupported by sufficient visual evidence stay unmeasured instead of being silently set to zero.":
        "Les champs sans preuve visuelle suffisante restent non mesurés, jamais mis à zéro en silence.",
    "Final report reused decoded JPEG frames already analysed during browser playback instead of rescanning the full capture.":
        "Le rapport final réutilise les images déjà analysées pendant la lecture dans le navigateur, sans relire toute la capture.",
    "Focused OCR uses uniform continuity probes plus extra samples around visual action peaks.":
        "La lecture ciblée du tableau de score combine des images régulières et des images supplémentaires autour des pics d'activité visuelle.",
    "Parallel browser capture: chronological source segments were analysed from one mosaic.":
        "Capture accélérée : les segments chronologiques de la vidéo ont été analysés depuis une seule mosaïque.",
    "Player identity requires side + visual track; duplicated cap numbers are never merged automatically.":
        "L'identité d'une joueuse exige le côté et un suivi visuel ; deux bonnets au même numéro ne sont jamais fusionnés automatiquement.",
    "Player identity requires side plus visual track; duplicate cap numbers are never merged automatically.":
        "L'identité d'une joueuse exige le côté et un suivi visuel ; deux bonnets au même numéro ne sont jamais fusionnés automatiquement.",
    "Player-level passes, shot attribution, possessions, exclusions and tactical shapes require verified tagging or dedicated models.":
        "Passes, attribution des tirs, possessions, exclusions et dispositifs tactiques par joueuse exigent un codage vérifié ou des modèles dédiés.",
    "Score, periods and event candidates remain confidence-labelled evidence, not fabricated official truth.":
        "Score, périodes et candidats d'événements restent des preuves avec niveau de confiance, pas des données officielles.",
    "Scoreboard OCR is a bounded verification pass over retained evidence; uncertain values stay unmeasured.":
        "La lecture du tableau de score est une vérification limitée aux images conservées ; les valeurs incertaines restent non mesurées.",
    "The fast pass does not yet visually resolve every player number/face or track the ball continuously.":
        "Le passage rapide ne reconnaît pas encore chaque numéro ou visage de joueuse et ne suit pas le ballon en continu.",
    "Third-party source pixels are transient: derived measurements are stored, source frames/clips/contact sheets are not persisted.":
        "Les images de la source tierce sont temporaires : seules les mesures dérivées sont enregistrées, pas les images, extraits ni planches.",
    "Turbo mode accelerates acquisition by analysing chronological segments in parallel.":
        "Le mode accéléré analyse en parallèle des segments chronologiques de la vidéo.",
    "Unsupported fields remain unmeasured rather than being silently set to zero.":
        "Les champs non pris en charge restent non mesurés, jamais mis à zéro en silence.",
}


_BASELINE = re.compile(r"Visual baseline completed on (\d+) sampled frames\. This is pre-analysis, not event recognition\.$")


def limitation_fr(text):
    """Traduction française d'une limite connue ; tout autre texte est rendu tel quel."""
    if not isinstance(text, str):
        return text
    m = _BASELINE.match(text.strip())  # P3-2230 : limite du moteur Vision de base, avec le nombre d'images
    if m:
        return (f"Analyse visuelle de base faite sur {m.group(1)} images échantillonnées : c'est une pré-analyse, "
                f"pas une reconnaissance d'événements.")
    return LIMITATIONS_FR.get(text.strip(), text)


def limitations_fr(items):
    """Liste de limites traduite, doublons (après traduction) retirés en gardant l'ordre."""
    out, seen = [], set()
    for item in items or []:
        fr = limitation_fr(item)
        key = fr if isinstance(fr, str) else repr(fr)
        if key in seen:
            continue
        seen.add(key)
        out.append(fr)
    return out
