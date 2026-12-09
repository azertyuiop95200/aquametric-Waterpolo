"""Source « lien YouTube public » : validation du lien, découpage, requête Gemini.

Aucune vidéo n'est téléchargée par AquaMetric : c'est l'API Gemini qui lit la vidéo
publique à partir de son lien (fonction officielle de l'API). Chaque séquence de 60 s
(+2 s de contexte) est demandée avec un découpage côté Gemini (start_offset/end_offset).
"""
from __future__ import annotations

import math
import re
from urllib.parse import parse_qs, urlparse

_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
YOUTUBE_FPS = 4          # cadence d'échantillonnage demandée à Gemini (images/s)


class YouTubeLinkError(ValueError):
    pass


def normalize_youtube_url(url: str) -> str:
    """Renvoie https://www.youtube.com/watch?v=ID ou lève YouTubeLinkError."""
    url = (url or "").strip()
    if not url:
        raise YouTubeLinkError("Lien YouTube manquant.")
    if "://" not in url:
        url = "https://" + url
    p = urlparse(url)
    host = (p.hostname or "").lower().rstrip(".")  # P3-60 : « youtube.com. » (nom de domaine complet)
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("m."):
        host = host[2:]
    vid = None
    if host == "youtu.be":
        vid = p.path.strip("/").split("/")[0]
    elif host in ("youtube.com", "music.youtube.com", "youtube-nocookie.com"):
        if p.path.rstrip("/") == "/watch":  # P3-60 : « /watch/?v=… » (barre finale ajoutée par certains partages)
            vid = (parse_qs(p.query).get("v") or [None])[0]
        else:
            parts = [x for x in p.path.split("/") if x]
            if len(parts) >= 2 and parts[0] in ("shorts", "live", "embed", "v", "watch"):
                vid = parts[1]
    if not vid or not _ID.match(vid):
        raise YouTubeLinkError("Lien YouTube non reconnu : utiliser l'adresse d'une vidéo (youtube.com/watch?v=… ou youtu.be/…).")
    return f"https://www.youtube.com/watch?v={vid}"


def parse_clock(value) -> float | None:
    """'1:02:03', '62:03', '3723', '3723.5' -> secondes. Vide -> None."""
    if value is None:
        return None
    s = str(value).strip().replace(",", ".")
    if not s:
        return None
    parts = s.split(":")
    if len(parts) > 3:
        raise ValueError("Format d'heure invalide (h:mm:ss).")
    try:
        nums = [float(x) for x in parts]
    except ValueError:
        raise ValueError("Format d'heure invalide (h:mm:ss).") from None
    # P1-219 : « nan », « inf », « 1e400 » sont des float valides : NaN passait les contrôles (début NaN accepté,
    # décalage NaN -> aucune action appariée, temps YouTube « nan ») ; l'infini donnait des temps infinis.
    if not all(math.isfinite(n) for n in nums) or any(n < 0 for n in nums) or any(n >= 60 for n in nums[1:]):
        raise ValueError("Format d'heure invalide (h:mm:ss).")
    total = 0.0
    for n in nums:
        total = total * 60 + n
    return total


def fmt_clock(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    h, r = divmod(seconds, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def segment_body(model: str, url: str, clip_start: float, clip_end: float, prompt: str, schema: dict,
                 offsets_as_strings: bool = False) -> dict:
    """Corps de requête Interactions API pour une séquence d'une vidéo YouTube publique."""
    if offsets_as_strings:
        so, eo = f"{clip_start:.3f}s", f"{clip_end:.3f}s"
    else:
        so, eo = round(clip_start, 3), round(clip_end, 3)
    return {"model": model, "store": False,
            "input": [{"type": "video", "uri": url,
                       "processing": {"type": "static", "fps": YOUTUBE_FPS, "start_offset": so, "end_offset": eo}},
                      {"type": "text", "text": prompt}],
            "generation_config": {"max_output_tokens": 18000},
            "response_format": {"type": "text", "mime_type": "application/json", "schema": schema}}


def youtube_prompt(base_prompt: str, clip_start: float, clip_end: float) -> str:
    return (base_prompt + f"""
Cette séquence est un extrait d'une vidéo YouTube, de {fmt_clock(clip_start)} à {fmt_clock(clip_end)}
de la vidéo complète. Donne second relatif au DÉBUT DE CET EXTRAIT (0 = {fmt_clock(clip_start)}),
entre 0 et {clip_end - clip_start:.0f}.""")


def relativize_seconds(payload: dict, clip_start: float, clip_end: float) -> dict:
    """Gemini peut renvoyer des temps relatifs à l'extrait (demandé) ou absolus dans la vidéo.
    Si toutes les valeurs dépassent la durée de l'extrait mais tombent dans [début, fin] de la
    vidéo, on les ramène au début de l'extrait. Sinon on laisse la validation stricte refuser."""
    actions = payload.get("actions")
    if not isinstance(actions, list):
        return payload  # la validation stricte refusera (P3-59)
    # P3-59 : une « action » qui n'est pas un objet levait AttributeError (code « processing ») ; elle est laissée
    # telle quelle et la validation stricte la refuse (« invalid_response », séquence à reprendre).
    actions = [a for a in actions if isinstance(a, dict)]
    span = clip_end - clip_start
    secs = [a.get("second") for a in actions
            if isinstance(a.get("second"), (int, float)) and not isinstance(a.get("second"), bool)]
    if secs and max(secs) > span + 0.15 and all(clip_start - 1 <= s <= clip_end + 1 for s in secs):
        for a in actions:
            a["second"] = max(0.0, min(span, float(a["second"]) - clip_start))
    return payload
