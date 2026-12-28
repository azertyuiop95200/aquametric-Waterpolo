import re
from urllib.parse import parse_qs, parse_qsl, unquote, urlencode, urlparse, urlunparse


def is_http_url(url: str) -> bool:
    if not url:
        return False
    try:
        parsed = urlparse(url.strip())
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except ValueError:
        return False


# « ; », « | » et « … » ne font jamais partie d'un lien YouTube : séparateurs de liens collés sur une ligne (P2-407).
_YT_LINK = re.compile(r"(?<![\w./-])(?:https?://)?(?:www\.|m\.|music\.)?(?:youtube\.com|youtu\.be|youtube-nocookie\.com)/[^\s<>\"'«»;|…]+",
                      re.I)


# P2-406 : liens « enveloppés » copiés tels quels depuis un résultat Google, un message Facebook / Messenger, la page de
# consentement aux cookies de YouTube (fréquente en Europe), un ancien lien de partage « attribution_link » ou YouTube
# Studio (club qui a mis le match en ligne). Avant, la vidéo n'était pas reconnue (« v%3D… » encodé, hôte inconnu) :
# lien refusé (400) alors qu'il désigne une vidéo précise. Seule la cible YouTube est extraite, jamais l'enveloppe.
_ZERO_WIDTH = re.compile("[\u200b\u200c\u200d\u2060\ufeff]")
_ANY_URL = re.compile(r"(?:https?://)?[A-Za-z0-9.-]+\.[A-Za-z]{2,}/[^\s<>\"'«»]*", re.I)


def _unwrap_link(token: str, depth: int = 0) -> str:
    """Cible YouTube d'un lien enveloppé (redirection Google / Facebook, consentement, attribution, Studio), sinon ''."""
    if depth > 3:
        return ""
    link = token if re.match(r"^https?://", token, re.I) else "https://" + token
    try:
        parsed = urlparse(link)
    except ValueError:
        return ""
    host = (parsed.hostname or "").lower()
    path = parsed.path or ""
    if host == "studio.youtube.com":
        found = re.match(r"^/video/([A-Za-z0-9_-]{11})(?:/|$)", path)
        return f"https://www.youtube.com/watch?v={found.group(1)}" if found else ""
    is_wrapper = (
        (re.match(r"^(?:www\.)?google\.[a-z.]{2,6}$", host) and path == "/url")
        or (host in {"l.facebook.com", "lm.facebook.com", "l.messenger.com", "l.instagram.com"} and path == "/l.php")
        or host == "consent.youtube.com"
        or (host in {"youtube.com", "www.youtube.com", "m.youtube.com"} and path == "/attribution_link")
        or (host in {"youtube.com", "www.youtube.com", "m.youtube.com"} and path == "/redirect")
    )
    if not is_wrapper:
        return ""
    params = parse_qs(parsed.query)
    for key in ("q", "url", "u", "continue", "next"):
        for value in params.get(key, []):
            target = unquote(value).strip() if "%" in value else value.strip()
            if target.startswith("/") and host.endswith("youtube.com"):
                target = "https://www.youtube.com" + target  # attribution_link?u=/watch%3Fv%3D…
            inner = _unwrap_link(target, depth + 1) or target
            if re.match(r"^https?://(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/", inner, re.I):
                return inner
    return ""


def _unwrap_text(text: str) -> str:
    """Texte collé avec ses liens enveloppés remplacés par la vidéo YouTube qu'ils désignent (P2-406)."""
    text = _ZERO_WIDTH.sub("", text or "").replace("&amp;", "&")
    # P2-407 : deux liens collés sans espace (« …youtu.be/AAAAAAAAAAAhttps://youtu.be/BBBBBBBBBBB ») : avant, un seul
    # lien d'identifiant faux (« AAAAAAAAAAAhttps ») et la 2e vidéo perdue sans le dire. Séparés, sauf derrière « = » ou
    # « / » (paramètre d'une redirection, chemin d'un autre site : inchangés).
    text = re.sub(r"(?<=[^\s=/(\[<\"'«:])(?=https?://)", " ", text)
    if not re.search(r"google\.|facebook\.com|messenger\.com|instagram\.com|consent\.youtube|attribution_link|"
                     r"studio\.youtube|youtube\.com/redirect", text, re.I):
        return text
    return _ANY_URL.sub(lambda m: _unwrap_link(m.group(0)) or m.group(0), text)


def normalize_video_url(url: str) -> str:
    """Lien collé tel quel → lien http(s) utilisable (P2-56).

    « www.youtube.com/watch?v=… » / « youtu.be/… » sans https:// (copié d'une barre d'adresse ou d'un message)
    reçoit https:// ; « music.youtube.com » devient www.youtube.com (même vidéo) ; un lien YouTube entouré de texte
    (« Match Q1 : https://youtu.be/… ») est extrait. Tout autre texte est rendu inchangé (la validation le refuse)."""
    raw = _unwrap_text((url or "").strip()).strip()
    found = _YT_LINK.search(raw)
    if not found:
        return raw
    link = found.group(0).rstrip(".,;)…")
    if not re.match(r"^https?://", link, re.I):
        link = "https://" + link
    # Schéma et nom d'hôte insensibles à la casse : « Youtube.com/watch?v=… » (majuscule ajoutée par le clavier d'un
    # téléphone) ou « HTTPS://WWW.YOUTUBE.COM/… » désignent la même vidéo. Le chemin et la requête (identifiant de la
    # vidéo, sensible à la casse) restent intacts (P2-332).
    link = re.sub(r"^(https?://[^/?#]+)", lambda m: m.group(1).lower(), link, count=1, flags=re.I)
    # P3-1591 : « youtube.com/watch?v%3DID%26t%3D30 » (requête encodée une fois de trop par une messagerie ou un
    # tableur, hors enveloppe P2-406) : avant, aucun identifiant lu (lien refusé). Requête décodée une seule fois.
    found_encoded = re.match(r"^(https://(?:www\.|m\.)?youtube\.com/watch\?)(v%3D[^#]*)$", link, re.I)
    if found_encoded:
        link = found_encoded.group(1) + unquote(found_encoded.group(2))
    return re.sub(r"^(https?://)music\.youtube\.com/", r"\1www.youtube.com/", link, flags=re.I)


def youtube_links(text: str) -> list[str]:
    """Tous les liens YouTube d'un texte (plusieurs par ligne possibles), normalisés, dans l'ordre."""
    return [normalize_video_url(m.group(0)) for m in _YT_LINK.finditer(_unwrap_text(text or ""))]


# P2-398 : chemins du lecteur intégré qui ressemblent à un identifiant de 11 caractères mais désignent le DIRECT d'une
# chaîne (« /embed/live_stream?channel=UC… », code d'intégration du site d'un club) ou une liste de lecture
# (« /embed/videoseries?list=… »). Avant, « live_stream » était pris pour l'identifiant d'une vidéo : lecteur du rapport
# vide (paramètre channel perdu), liens horodatés « watch?v=live_stream&t=… » morts. Traités comme une liste de lecture.
_EMBED_PSEUDO_IDS = {"live_stream", "videoseries"}


# P2-1590 : un identifiant de vidéo YouTube fait EXACTEMENT 11 caractères. Avant, 6 suffisaient : un lien tronqué à
# l'affichage (« https://youtu.be/dQw4w9W… » copié d'un message WhatsApp / Facebook, fin de ligne coupée) était pris pour
# une autre vidéo (inexistante) : capture et lecteurs du rapport vides, partie de match enregistrée sous un faux
# identifiant, sans le dire. Un identifiant plus long que 11 n'est pas non plus tronqué en silence.
_YT_ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")


def truncated_youtube_link(url: str) -> bool:
    """Lien YouTube de vidéo (watch?v=, youtu.be/, shorts/, live/, embed/) dont l'identifiant (6 caractères ou plus, ce
    qui était pris pour une vidéo avant P2-1590) n'a pas 11 caractères. Plus court : comportement inchangé (page gardée
    comme lien générique à capturer)."""
    try:
        parsed = urlparse((url or "").strip())
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    if host == "youtu.be":
        candidate = parsed.path.strip("/").split("/")[0]
    elif host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com",
                  "www.youtube-nocookie.com"}:
        found = re.match(r"^/(?:shorts|live|embed|v|e|watch)/([^/?#]*)", parsed.path or "")
        if found:
            candidate = found.group(1)
        elif (parsed.path or "").rstrip("/") == "/watch":
            candidate = (parse_qs(parsed.query).get("v") or [""])[0]
        else:
            return False
    else:
        return False
    if not candidate or candidate.lower() in _EMBED_PSEUDO_IDS:
        return False
    return (len(candidate) >= 6 and re.fullmatch(r"[A-Za-z0-9_-]+", candidate) is not None
            and not _YT_ID_RE.fullmatch(candidate))


# Sonde 597 : page YouTube qui ne passe aucune vidéo du match (liste de lecture seule, chaîne, recherche, accueil). Avant,
# acceptée comme « page générique à capturer » : partage d'onglet d'une liste de vignettes (rien à lire), ou vidéos
# enchaînées par la lecture automatique sans chronologie des parties (décalages non calés). Le direct d'une chaîne
# (« /@club/live », « /channel/UC…/live ») et le lecteur intégré (« /embed/live_stream », « /embed/videoseries ») restent
# acceptés : ils lisent une vidéo.
_YT_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
_CHANNEL_TABS = {"", "videos", "streams", "shorts", "featured", "playlists", "community", "about", "podcasts", "releases",
                 "search", "posts"}


def youtube_listing_page(url: str) -> str:
    """« playlist », « chaîne », « recherche » ou « accueil » pour une page YouTube sans vidéo précise ; '' sinon."""
    try:
        parsed = urlparse((url or "").strip())
    except ValueError:
        return ""
    if (parsed.hostname or "").lower() not in _YT_HOSTS:
        return ""
    query = parse_qs(parsed.query)
    segments = [seg for seg in (parsed.path or "").split("/") if seg]
    if query.get("v"):
        return ""
    if not segments:
        return "accueil"
    head = segments[0].lower()
    if head == "playlist":
        return "playlist"
    if head == "results":
        return "recherche"
    if head in {"feed", "gaming"}:
        return "accueil"
    if head.startswith("@"):
        tab = segments[1].lower() if len(segments) > 1 else ""
        return "chaîne" if tab in _CHANNEL_TABS else ""
    if head in {"channel", "c", "user"} and len(segments) >= 2:
        tab = segments[2].lower() if len(segments) > 2 else ""
        return "chaîne" if tab in _CHANNEL_TABS else ""
    return ""


_LISTING_REASONS = {
    "playlist": "Ce lien est une liste de lecture YouTube, pas une vidéo",
    "chaîne": "Ce lien mène à une chaîne YouTube, pas à une vidéo",
    "recherche": "Ce lien est une recherche YouTube, pas une vidéo",
    "accueil": "Ce lien mène à l'accueil de YouTube, pas à une vidéo",
}


def youtube_listing_reason(url: str) -> str:
    """Message d'erreur pour ``youtube_listing_page`` ('' si le lien désigne une vidéo ou n'est pas YouTube)."""
    kind = youtube_listing_page(url)
    if not kind:
        return ""
    return (_LISTING_REASONS[kind] + " : ouvrez la vidéo du match et copiez son lien (bouton « Partager »). Match en "
            "plusieurs vidéos : collez un lien par partie, un par ligne.")


def youtube_embed(url: str) -> str | None:
    if not url or not is_http_url(url):
        return None
    patterns = [
        r"(?:www\.)?youtube\.com/watch\?(?:[^#]*&)?v=([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])",
        r"(?:www\.)?youtu\.be/([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])",
        r"(?:www\.)?youtube\.com/embed/([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])",
        r"(?:www\.)?youtube\.com/shorts/([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])",
        r"(?:www\.)?youtube\.com/live/([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])",
        # Anciens formats encore partagés : /v/ID (ancien lecteur Flash) et /watch/ID (liens d'applications).
        r"(?:www\.)?youtube\.com/v/([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])",
        r"(?:www\.)?youtube\.com/watch/([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])",
        # P3-1601 : ancien lien court /e/ID (partages anciens, encore servi par YouTube : redirige vers la vidéo).
        r"(?:www\.)?youtube\.com/e/([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])",
        r"(?:www\.)?youtube-nocookie\.com/embed/([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])",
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
