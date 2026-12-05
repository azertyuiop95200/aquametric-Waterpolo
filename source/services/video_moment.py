"""Liens « revoir à t » vers la vidéo distante d'un match, y compris en plusieurs liens YouTube (P1-114).

Un instant de la chronologie du match (secondes) ne correspond à ``match.video_url`` que pour une vidéo
unique. Pour un match en plusieurs parties YouTube, il faut ouvrir la BONNE partie à l'instant local ;
si l'instant n'est dans aucune partie calée (durées non relevées), aucun lien plutôt qu'un mauvais moment.
"""
from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from services.video import timestamped_video_url, youtube_embed


def match_youtube_parts(match, db=None) -> list[dict]:
    """Parties YouTube du match (vide si fichier importé, lien unique ou session introuvable)."""
    if match is None or getattr(match, "video_path", ""):
        return []
    try:
        from sqlalchemy import select
        from sqlalchemy.orm import object_session

        from match_stats_models import MatchYoutubeParts
        from services.youtube_parts import loads

        session = db if db is not None else object_session(match)
        if session is None or getattr(match, "id", None) is None:
            return []
        row = session.scalar(select(MatchYoutubeParts).where(MatchYoutubeParts.match_id == match.id))
        return loads(row.parts_json) if row else []
    except Exception:
        return []


def segment_embed(video_url: str, start_second: float, end_second: float) -> str:
    base = youtube_embed(video_url)
    if not base:
        return ""
    parsed = urlparse(base)
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    start = max(0, int(float(start_second or 0)))
    end = max(start + 1, int(float(end_second or start + 1)))
    params.update({"start": str(start), "end": str(end), "rel": "0", "autoplay": "0",
                   "playsinline": "1", "loop": "0"})
    return urlunparse(parsed._replace(query=urlencode(params)))


def remote_links(match, start_second: float, end_second: float, parts: list[dict] | None = None) -> tuple[str, str]:
    """(lien « revoir à t », lecteur intégré borné) pour une fenêtre de la chronologie du match."""
    if parts is None:
        parts = match_youtube_parts(match)
    if len(parts or []) > 1:
        from services.youtube_parts import part_window

        window = part_window(parts, start_second, end_second)
        if window is None:
            return "", ""
        url, local_start, local_end = window
        return timestamped_video_url(url, local_start), segment_embed(url, local_start, local_end)
    url = getattr(match, "video_url", "") or ""
    if url:
        return timestamped_video_url(url, start_second), segment_embed(url, start_second, end_second)
    return "", ""


def moment_url(match, second: float, parts: list[dict] | None = None) -> str:
    """Lien vers la vidéo distante à l'instant ``second`` de la chronologie du match ("" si non plaçable)."""
    try:
        second = max(0.0, float(second or 0))
    except (TypeError, ValueError):
        return ""
    return remote_links(match, second, second + 1.0, parts)[0]
