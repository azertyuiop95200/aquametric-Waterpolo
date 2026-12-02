"""Plusieurs liens YouTube pour un même match (ex. une vidéo par période) — pur Python.

Rien n'est téléchargé : chaque partie est lue dans le lecteur YouTube officiel. La chronologie du
match est la concaténation des parties ; le décalage d'une partie est la somme des durées des
parties précédentes, durées relevées par le lecteur YouTube (jamais devinées). Tant qu'une durée
précédente est inconnue, le décalage de la partie n'est pas connu et aucun instant global n'est
inventé.
"""
from __future__ import annotations

import json

from services.video import youtube_video_id

MAX_PARTS = 12
MAX_DURATION_S = 6 * 3600


def parse_links(text: str) -> tuple[list[dict], list[str]]:
    """Un lien YouTube par ligne → parties ordonnées ``[{url, video_id, duration_s}]`` et erreurs.

    Lignes vides ignorées ; lien non YouTube ou doublon = erreur (rien n'est enregistré par l'appelant
    s'il y a une erreur, pour ne pas décaler la chronologie en silence).
    """
    parts, errors, seen = [], [], set()
    for number, line in enumerate((text or "").splitlines(), start=1):
        url = line.strip()
        if not url:
            continue
        video_id = youtube_video_id(url)
        if not video_id:
            errors.append(f"ligne {number} : « {url[:60]} » n'est pas un lien de vidéo YouTube")
            continue
        if video_id in seen:
            errors.append(f"ligne {number} : vidéo {video_id} déjà listée")
            continue
        seen.add(video_id)
        parts.append({"url": url[:500], "video_id": video_id, "duration_s": None})
    if len(parts) > MAX_PARTS:
        errors.append(f"trop de liens ({len(parts)}, max {MAX_PARTS})")
    if not parts and not errors:
        errors.append("aucun lien YouTube fourni")
    return parts, errors


def keep_known_durations(new_parts: list[dict], old_parts: list[dict]) -> list[dict]:
    """Conserve les durées déjà relevées pour les vidéos qui restent dans la liste."""
    known = {p.get("video_id"): p.get("duration_s") for p in old_parts or []}
    return [dict(p, duration_s=known.get(p["video_id"]) or p.get("duration_s")) for p in new_parts]


def valid_duration(value) -> float | None:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    if not (1 <= seconds <= MAX_DURATION_S):
        return None
    return round(seconds, 3)


def offsets(parts: list[dict]) -> list[float]:
    """Décalages connus (s) : préfixe des parties dont toutes les précédentes ont une durée relevée."""
    result, total = [], 0.0
    for index, part in enumerate(parts or []):
        result.append(round(total, 3))
        duration = valid_duration(part.get("duration_s"))
        if duration is None:
            break  # les parties suivantes ont un décalage inconnu
        total += duration
    return result


def locate(parts: list[dict], global_s: float) -> tuple[int, float] | None:
    """Instant global → (index de partie, instant dans la partie) ; None si hors des parties calées."""
    known = offsets(parts)
    if not known or global_s is None or global_s < 0:
        return None
    for index in range(len(known) - 1, -1, -1):
        if global_s >= known[index]:
            duration = valid_duration(parts[index].get("duration_s"))
            local = global_s - known[index]
            if duration is not None and local > duration + 0.5:
                return None
            return index, round(local, 3)
    return None


def dumps(parts: list[dict]) -> str:
    return json.dumps(parts, ensure_ascii=False)


def loads(text: str) -> list[dict]:
    try:
        data = json.loads(text or "[]")
    except (TypeError, ValueError):
        return []
    parts = []
    for item in data if isinstance(data, list) else []:
        if isinstance(item, dict) and item.get("video_id"):
            parts.append({"url": str(item.get("url") or ""), "video_id": str(item["video_id"]),
                          "duration_s": valid_duration(item.get("duration_s"))})
    return parts


def shift_candidates(candidates: list[dict], offset_s: float, limit: int = 12) -> list[dict]:
    """Candidats d'une capture de partie (instants dans SA vidéo) -> instants dans la chronologie du match.

    Les candidats restent des candidats à vérifier : seul l'instant est recalé, rien n'est confirmé.
    """
    rows = []
    for c in candidates or []:
        try:
            local = float(c.get("second"))
        except (TypeError, ValueError):
            continue
        if local < 0:
            continue
        rows.append(dict(c, local_s=round(local, 3), global_s=round(float(offset_s or 0) + local, 3)))
    rows.sort(key=lambda r: r["global_s"])
    return rows[:limit]
