import re
from urllib.parse import urlparse


def is_http_url(url: str) -> bool:
    if not url:
        return False
    try:
        parsed = urlparse(url.strip())
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except ValueError:
        return False


_YOUTUBE_PREFIX = re.compile(r"^(?:www\.|m\.)?(?:youtube\.com|youtu\.be|youtube-nocookie\.com)/", re.I)


def normalize_video_url(url: str) -> str:
    """Lien collé sans « https:// » (ex. « youtu.be/ID », « www.youtube.com/watch?v=ID ») -> lien https.

    Seuls les hôtes YouTube connus sont complétés ; tout autre texte est rendu tel quel (puis refusé
    par la validation habituelle s'il n'est pas un lien http/https)."""
    url = (url or "").strip()
    if url.startswith("//"):
        url = url[2:]
    if not re.match(r"^[a-z][a-z0-9+.-]*://", url, re.I) and _YOUTUBE_PREFIX.match(url):
        return "https://" + url
    return url


def youtube_embed(url: str) -> str | None:
    if not url or not is_http_url(url):
        return None
    patterns = [
        r"(?:www\.)?youtube\.com/watch\?(?:[^#]*&)?v=([A-Za-z0-9_-]{6,})",
        r"(?:www\.)?youtu\.be/([A-Za-z0-9_-]{6,})",
        r"(?:www\.)?youtube\.com/embed/([A-Za-z0-9_-]{6,})",
        r"(?:www\.)?youtube\.com/shorts/([A-Za-z0-9_-]{6,})",
        r"(?:www\.)?youtube\.com/live/([A-Za-z0-9_-]{6,})",
        r"(?:www\.)?youtube-nocookie\.com/embed/([A-Za-z0-9_-]{6,})",
    ]
    host = (urlparse(url).hostname or "").lower()
    if host not in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
                    "youtube-nocookie.com", "www.youtube-nocookie.com"}:
        return None
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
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
    seconds = max(0, int(float(second)))
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        separator = "&" if parsed.query else "?"
        return f"{url}{separator}t={seconds}s"
    if host == "youtu.be":
        separator = "&" if parsed.query else "?"
        return f"{url}{separator}t={seconds}s"
    return url
