"""P1-840 / P1-842 : gros envois refusés AVANT d'être écrits sur le disque du serveur.

FastAPI lit tout le corps d'un formulaire (fichiers compris, dans un fichier temporaire) avant d'appeler la route :
- un visiteur NON connecté pouvait écrire autant de Go qu'il voulait sur le disque, la connexion n'étant vérifiée
  qu'après ;
- un disque presque plein n'était découvert qu'à la fin de l'envoi (erreur 500, ou « error parsing the body »).

Le contrôle lit seulement l'en-tête ``Content-Length`` et la session ; les petits envois ne sont pas concernés.
"""
from __future__ import annotations

import errno
import os
import shutil
import tempfile
from pathlib import Path

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse

BIG_BODY_BYTES = 1024 * 1024
DISK_RESERVE_BYTES = 100 * 1024 * 1024
_DISK_FULL = {errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)}
# Routes sans session, protégées par une clé « Bearer » vérifiée avant la lecture du corps.
_TOKEN_PATHS = {"/api/station/import"}


def is_disk_full(exc: BaseException | None) -> bool:
    """Vrai si l'erreur (ou une de ses causes) est « plus de place sur le disque » / quota atteint."""
    seen = 0
    while exc is not None and seen < 10:
        if isinstance(exc, OSError) and exc.errno in _DISK_FULL:
            return True
        exc, seen = exc.__cause__ or exc.__context__, seen + 1
    return False


def ffmpeg_disk_full(output) -> bool:
    """P1-844 : ffmpeg s'est arrêté parce que le disque est plein (et non à cause du fichier vidéo)."""
    text = output.decode("utf-8", "replace") if isinstance(output, bytes) else str(output or "")
    return "No space left on device" in text or "Disk quota exceeded" in text


def low_disk_note(directory: Path, minimum: int = 20 * 1024 * 1024) -> str:
    """P1-844 : phrase pour le rapport quand le disque des extraits est plein, sinon « »."""
    try:
        free = shutil.disk_usage(_existing(Path(directory))).free
    except OSError:
        return ""
    if free >= minimum:
        return ""
    return (f"Disque du serveur plein (il reste {_size(free)}) : des extraits vidéo et images n’ont pas pu être enregistrés. "
            "Supprime d’anciens matchs avec vidéo, puis relance l’analyse. Les mesures et les moments listés ne sont pas concernés.")


DISK_FULL_MESSAGE = ("Espace disque insuffisant sur le serveur : l’envoi n’a pas pu être enregistré. Supprime d’anciens "
                     "matchs avec vidéo, ou importe un fichier plus léger.")


def _size(value: int) -> str:
    if value >= 1024 ** 3:
        return f"{value / 1024 ** 3:.1f} Go".replace(".", ",")
    return f"{max(0, value) // 1024 ** 2} Mo"


def _existing(path: Path) -> Path:
    path = path.absolute()
    while not path.exists() and path != path.parent:
        path = path.parent
    return path


def disk_shortage(length: int, upload_dir: Path, temp_dir: Path | None = None) -> str:
    """Message si ``length`` octets ne tiennent pas : fichier temporaire de réception PUIS copie dans les vidéos."""
    temp = _existing(Path(temp_dir or tempfile.gettempdir()))
    target = _existing(Path(upload_dir))
    try:
        same = temp.stat().st_dev == target.stat().st_dev
        checks = [(target, 2 * length)] if same else [(temp, length), (target, length)]
        for place, needed in checks:
            free = shutil.disk_usage(place).free
            if needed + DISK_RESERVE_BYTES > free:
                return (f"Espace disque insuffisant sur le serveur pour cet envoi de {_size(length)} : il faut environ "
                        f"{_size(needed + DISK_RESERVE_BYTES)} libres, il en reste {_size(free)}. Rien n’a été enregistré. "
                        "Supprime d’anciens matchs avec vidéo, ou importe des fichiers plus légers.")
    except OSError:
        return ""  # espace illisible : ne jamais refuser sans preuve
    return ""


class UploadGuardMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") not in {"POST", "PUT", "PATCH"}:
            return await self.app(scope, receive, send)
        request = Request(scope)
        raw = request.headers.get("content-length", "")
        length = int(raw) if raw.isascii() and raw.isdigit() else None
        if length is not None and length <= BIG_BODY_BYTES:
            return await self.app(scope, receive, send)
        local = os.getenv("AQUAMETRIC_LOCAL", "0") == "1"  # logiciel local : tout visiteur est l'utilisateur du PC
        anonymous = not local and scope["path"] not in _TOKEN_PATHS and not (scope.get("session") or {}).get("user_id")
        if anonymous and length is not None:
            from services.safe_redirect import login_url_for
            # Même réponse que la route elle-même (gestionnaire 401), sans lire le corps.
            return await RedirectResponse(login_url_for(scope["path"], request.url.query), status_code=303)(scope, receive, send)
        if anonymous:
            return await self.app(scope, _bounded(receive), send)  # taille non annoncée : arrêt à la limite
        if length is not None:
            from premium_ingest_routes import UPLOAD_DIR
            message = disk_shortage(length, UPLOAD_DIR)
            if message:
                return await _refusal(scope, receive, message)(scope, receive, send)
        await self.app(scope, receive, send)


def _bounded(receive):
    total = 0

    async def limited():
        nonlocal total
        message = await receive()
        total += len(message.get("body") or b"")
        if total > BIG_BODY_BYTES:
            raise HTTPException(status_code=401, detail="Connexion requise.")
        return message
    return limited


def _refusal(scope, receive, message: str):
    from services.html_errors import wants_html_page
    request = Request(scope, receive)
    if wants_html_page(request):
        from main import _form_error_page
        return _form_error_page(request, 507, message)
    return JSONResponse({"detail": message}, status_code=507)
