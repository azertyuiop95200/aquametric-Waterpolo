"""Ménage du disque, au démarrage du serveur puis chaque heure. Jamais une vidéo de match ni une mesure enregistrée.

- P2-853 : envois par morceaux abandonnés. Avant, ils restaient tant que personne ne commençait un AUTRE envoi.
- P2-854 : images d'une capture YouTube remplacée. Environ 1 Go par match (3,2 Mbit/s), gardé pour toujours à chaque
  nouvelle capture du même match (reprise d'une capture ratée, partie suivante). Le site ne relit que la DERNIÈRE capture
  (``latest_capture_root``) et celles dont une analyse d'actions découpe ses extraits à la demande
  (``VideoActionAnalysis.source_path``) : gardées. État, rapport publié et extraits déjà découpés sont gardés aussi.
"""
from __future__ import annotations

import asyncio
import re
import shutil
import time
from pathlib import Path

KEEP_CAPTURE_S = 24 * 3600
_SESSION = re.compile(r"(u\d+_m\d+)_[0-9a-f]{32}")


def _last_activity(root: Path) -> float:
    stamps = []
    for path in (root, root / "progress.json", root / "capture.webm", root / "live_frames"):
        try:
            stamps.append(path.stat().st_mtime)
        except OSError:
            pass
    return max(stamps, default=0.0)


def _captures_with_actions() -> set[str]:
    from sqlalchemy import select
    from db import SessionLocal
    from models import VideoActionAnalysis
    with SessionLocal() as db:
        paths = db.scalars(select(VideoActionAnalysis.source_path).where(
            VideoActionAnalysis.source_kind == "browser_capture").distinct())
        return {Path(path).parent.name for path in paths if path}


def purge_replaced_captures(upload_dir: Path, now: float | None = None) -> int:
    """Efface les images des captures suivies d'une plus récente du même match et sans activité depuis 24 h."""
    now, removed = time.time() if now is None else now, 0
    sessions: dict[str, list[tuple[float, Path]]] = {}
    for root in (Path(upload_dir) / ".browser_capture_sessions").glob("u*_m*_*"):
        found = _SESSION.fullmatch(root.name)
        try:  # même ordre que latest_capture_root : date de l'état
            if found and root.is_dir():
                sessions.setdefault(found.group(1), []).append(((root / "progress.json").stat().st_mtime, root))
        except OSError:
            continue  # état absent : capture non reconnue par le site, laissée telle quelle
    if all(len(rows) < 2 for rows in sessions.values()):
        return 0
    used = _captures_with_actions()  # base illisible : exception, donc rien n'est effacé
    for rows in sessions.values():
        for _, root in sorted(rows, key=lambda row: row[0])[:-1]:
            media = [p for p in (root / "capture.webm", root / "derived", root / "live_frames") if p.exists()]
            if not media or root.name in used or now - _last_activity(root) < KEEP_CAPTURE_S:
                continue
            if any((Path(upload_dir) / ".travaux").glob(f"capture_*_{root.name}.json")):  # reprise prévue (P1-851)
                continue
            for path in media:
                if path.is_dir():
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        pass
            removed += 1
    return removed


def clean(upload_dir: Path) -> None:
    from services.resumable_upload import purge
    for task in (purge, purge_replaced_captures):
        try:
            task(upload_dir)
        except Exception as exc:  # un ménage raté n'empêche ni le suivant ni le serveur
            print(f"[menage] {task.__name__} : {type(exc).__name__}: {exc}")


async def clean_loop(upload_dir: Path, every_s: float = 3600) -> None:
    while True:
        await asyncio.to_thread(clean, upload_dir)
        await asyncio.sleep(every_s)
