import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse


def is_http_url(url: str) -> bool:
    if not url:
        return False
    try:
        parsed = urlparse(url.strip())
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except ValueError:
        return False


_YT_LINK = re.compile(r"(?<![\w./-])(?:https?://)?(?:www\.|m\.|music\.)?(?:youtube\.com|youtu\.be|youtube-nocookie\.com)/[^\s<>\"'«»]+",
                      re.I)


def normalize_video_url(url: str) -> str:
    """Lien collé tel quel → lien http(s) utilisable (P2-56).

    « www.youtube.com/watch?v=… » / « youtu.be/… » sans https:// (copié d'une barre d'adresse ou d'un message)
    reçoit https:// ; « music.youtube.com » devient www.youtube.com (même vidéo) ; un lien YouTube entouré de texte
    (« Match Q1 : https://youtu.be/… ») est extrait. Tout autre texte est rendu inchangé (la validation le refuse)."""
    raw = (url or "").strip()
    found = _YT_LINK.search(raw)
    if not found:
        return raw
    link = found.group(0).rstrip(".,;)")
    if not re.match(r"^https?://", link, re.I):
        link = "https://" + link
    # Schéma et nom d'hôte insensibles à la casse : « Youtube.com/watch?v=… » (majuscule ajoutée par le clavier d'un
    # téléphone) ou « HTTPS://WWW.YOUTUBE.COM/… » désignent la même vidéo. Le chemin et la requête (identifiant de la
    # vidéo, sensible à la casse) restent intacts (P2-332).
    link = re.sub(r"^(https?://[^/?#]+)", lambda m: m.group(1).lower(), link, count=1, flags=re.I)
    return re.sub(r"^(https?://)music\.youtube\.com/", r"\1www.youtube.com/", link, flags=re.I)


def youtube_links(text: str) -> list[str]:
    """Tous les liens YouTube d'un texte (plusieurs par ligne possibles), normalisés, dans l'ordre."""
    return [normalize_video_url(m.group(0)) for m in _YT_LINK.finditer(text or "")]


# P2-398 : chemins du lecteur intégré qui ressemblent à un identifiant de 11 caractères mais désignent le DIRECT d'une
# chaîne (« /embed/live_stream?channel=UC… », code d'intégration du site d'un club) ou une liste de lecture
# (« /embed/videoseries?list=… »). Avant, « live_stream » était pris pour l'identifiant d'une vidéo : lecteur du rapport
# vide (paramètre channel perdu), liens horodatés « watch?v=live_stream&t=… » morts. Traités comme une liste de lecture.
_EMBED_PSEUDO_IDS = {"live_stream", "videoseries"}


def youtube_embed(url: str) -> str | None:
    if not url or not is_http_url(url):
        return None
    patterns = [
        r"(?:www\.)?youtube\.com/watch\?(?:[^#]*&)?v=([A-Za-z0-9_-]{6,})",
        r"(?:www\.)?youtu\.be/([A-Za-z0-9_-]{6,})",
        r"(?:www\.)?youtube\.com/embed/([A-Za-z0-9_-]{6,})",
        r"(?:www\.)?youtube\.com/shorts/([A-Za-z0-9_-]{6,})",
        r"(?:www\.)?youtube\.com/live/([A-Za-z0-9_-]{6,})",
        # Anciens formats encore partagés : /v/ID (ancien lecteur Flash) et /watch/ID (liens d'applications).
        r"(?:www\.)?youtube\.com/v/([A-Za-z0-9_-]{6,})",
        r"(?:www\.)?youtube\.com/watch/([A-Za-z0-9_-]{6,})",
        r"(?:www\.)?youtube-nocookie\.com/embed/([A-Za-z0-9_-]{6,})",
    ]
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if host not in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be",
                    "youtube-nocookie.com", "www.youtube-nocookie.com"}:
        return None
    # Hôte comparé en minuscules (« www.YouTube.com/watch?v=… ») ; l'identifiant garde sa casse (P2-332).
    target = urlunparse(parsed._replace(netloc=parsed.netloc.lower()))
    for pattern in patterns:
        match = re.search(pattern, target)
        if match:
            if match.group(1).lower() in _EMBED_PSEUDO_IDS:
                return None  # P2-398 : direct d'une chaîne / liste de lecture, pas une vidéo précise
            return f"https://www.youtube.com/embed/{match.group(1)}?enablejsapi=1&playsinline=1"
    return None


def youtube_video_id(url: str) -> str:
    """Identifiant de la vidéo YouTube d'un lien reconnu par ``youtube_embed`` ('' sinon)."""
    embed = youtube_embed(url)
    if not embed:
        return ""
    return embed.split("/embed/", 1)[1].split("?", 1)[0]


def timestamped_video_url(url: str, second: float) -> str:
    """Return a safe study link pointing as close as possible to a timestamp.

    For YouTube this uses the documented URL timestamp convention. Other remote
    sources are left untouched because their timestamp semantics differ.
    """
    if not is_http_url(url):
        return ""
    try:
        seconds = max(0, int(float(second)))
    except (TypeError, ValueError, OverflowError):  # NaN / inf / vide : début de la vidéo
        seconds = 0
    url = url.strip()
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    video_id = youtube_video_id(url)
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com",
                "www.youtube-nocookie.com"} and video_id and parsed.path.rstrip("/") != "/watch":
        # Lecteur intégré (/embed/…, ignore « t ») ou /shorts/, /live/, /v/, /watch/ID : lien de lecture standard
        # (P1-120, P2-85).
        return f"https://www.youtube.com/watch?v={video_id}&t={seconds}s"
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}:
        # Un lien partagé « à l'instant » (…&t=465s, ?start=…, #t=…) garde sinon son propre instant : le « t »
        # ajouté en double était ignoré et chaque « revoir à t » ouvrait le même moment (P1-120).
        kept = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True)
                if k not in {"t", "start", "time_continue"}]
        if video_id:
            # « v=ID%26t=3 » (lien mal encodé) : le paramètre v garde seulement l'identifiant reconnu, sinon le lien
            # « revoir à t » ouvrait une vidéo introuvable (P2-332).
            kept = [(k, video_id if k == "v" else v) for k, v in kept]
        kept.append(("t", f"{seconds}s"))
        return urlunparse(parsed._replace(query=urlencode(kept, safe=":/"), fragment=""))
    return url
