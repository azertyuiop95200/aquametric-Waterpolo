"""P1-1467 : journal d'actions daté par le seul temps vidéo, importé AVANT que l'analyse de la vidéo ait lu le tableau.

Envoyé avec la vidéo dans le formulaire de création (cas courant : vidéo + timeline Sportscode / CSV ``video_s``), le
journal ne peut pas encore être daté : ses actions sont comptées sans date (P0-926 / P1-941) et la page disait
« lancer l'analyse vidéo … puis réimporter ce fichier ». Le fichier était perdu pour l'utilisatrice, qui devait le
retrouver et le réimporter à la main. Il est désormais GARDÉ (``UPLOAD_DIR/.stats_pending/match_<id>.json``) avec
les réglages de l'import ; quand l'analyse a lu le tableau, la page Statistiques propose de le dater en un clic
(même import, période et chrono lus au tableau à chaque instant, rien d'extrapolé).
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)

STORE_DIR = ".stats_pending"
MAX_BYTES = 4_000_000


def _path(upload_dir, match_id: int) -> Path:
    return Path(upload_dir) / STORE_DIR / f"match_{int(match_id)}.json"


def digest(text) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()


def store(upload_dir, match_id: int, files, options: dict, box_hash: str = "", team_label: str = "") -> bool:
    """Garde les fichiers ENVOYÉS [(nom, octets)] et les réglages de l'import ; False si trop gros ou impossible à écrire."""
    data = {"files": [[str(n)[:200], base64.b64encode(bytes(b)).decode("ascii")] for n, b in files or [] if b is not None],
            "options": dict(options or {}),
            "box_hash": box_hash, "team_label": str(team_label or "")[:200]}
    raw = json.dumps(data, ensure_ascii=False)
    if not data["files"] or len(raw.encode("utf-8")) > MAX_BYTES:
        return False
    path = _path(upload_dir, match_id)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(raw, encoding="utf-8")
        tmp.replace(path)
        return True
    except OSError:
        log.exception("journal vidéo non gardé (match %s)", match_id)
        return False


def load(upload_dir, match_id: int) -> dict | None:
    try:
        data = json.loads(_path(upload_dir, match_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("files"), list) or not data["files"]:
        return None
    try:
        files = [(Path(str(f[0])).name or "journal.csv", base64.b64decode(str(f[1]), validate=True))
                 for f in data["files"] if isinstance(f, list) and len(f) == 2]
    except ValueError:
        return None
    if not files:
        return None
    return {"files": files, "options": data.get("options") if isinstance(data.get("options"), dict) else {},
            "box_hash": str(data.get("box_hash") or ""), "team_label": str(data.get("team_label") or "")}


def clear(upload_dir, match_id: int) -> None:
    try:
        _path(upload_dir, match_id).unlink(missing_ok=True)
    except OSError:
        log.exception("journal vidéo gardé non effacé (match %s)", match_id)

