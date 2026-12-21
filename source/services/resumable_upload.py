"""P1-846 : envoi d'une vidéo par morceaux, repris là où il s'est arrêté.

Une vidéo de match (jusqu'à plusieurs Go) partait en une seule requête : une coupure du réseau, même à 95 %, faisait
tout recommencer depuis zéro. Le navigateur envoie maintenant des morceaux de quelques Mo ; le serveur dit combien
d'octets il a déjà (taille du fichier partiel, seule référence) et la suite part de là, y compris après avoir rechargé
la page et rechoisi le même fichier (même nom, même taille, même date).

Fichiers : ``UPLOAD_DIR/.envois/u<compte>/<clé>.part`` + ``.json`` (nom, taille), effacés après 24 h sans activité.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

CHUNK_BYTES = 4 * 1024 * 1024
MAX_CHUNK_BYTES = 8 * 1024 * 1024
KEEP_S = 24 * 3600
MAX_PENDING = 24  # deux matchs de 12 parties ; au-delà, le plus ancien est effacé
_KEY = re.compile(r"[0-9a-f]{40}")
_LOCK = threading.Lock()
_BUSY: set[str] = set()


class UploadProblem(Exception):
    def __init__(self, status: int, message: str, received: int | None = None):
        super().__init__(message)
        self.status, self.message, self.received = status, message, received


def folder(upload_dir: Path, user_id: int) -> Path:
    return Path(upload_dir) / ".envois" / f"u{int(user_id)}"


def key_for(name: str, size: int, modified: int) -> str:
    return hashlib.sha256(json.dumps([name, size, modified], ensure_ascii=True).encode()).hexdigest()[:40]


def _paths(upload_dir: Path, user_id: int, key: str) -> tuple[Path, Path]:
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise UploadProblem(404, "Envoi introuvable.")
    base = folder(upload_dir, user_id)
    return base / f"{key}.part", base / f"{key}.json"


def _read(upload_dir: Path, user_id: int, key: str) -> tuple[Path, dict]:
    part, meta = _paths(upload_dir, user_id, key)
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
        part.stat()
    except (OSError, ValueError):
        raise UploadProblem(404, "Envoi introuvable ou expiré : choisis de nouveau le fichier.") from None
    return part, data


def purge(upload_dir: Path, now: float | None = None) -> int:
    """Efface les envois abandonnés (aucun morceau reçu depuis 24 h), tous comptes confondus."""
    now, removed = time.time() if now is None else now, 0
    for part in (Path(upload_dir) / ".envois").glob("u*/*.part"):
        try:
            if now - part.stat().st_mtime > KEEP_S:
                part.unlink()
                part.with_suffix(".json").unlink(missing_ok=True)
                removed += 1
        except OSError:
            continue
    return removed


async def purge_loop(upload_dir: Path, every_s: float = 3600) -> None:
    """P2-853 : ménage au démarrage puis chaque heure. Avant, un envoi abandonné (jusqu'à 24 fichiers de 1 Go) restait
    sur le disque tant que personne ne commençait un AUTRE envoi par morceaux."""
    import asyncio
    while True:
        try:
            await asyncio.to_thread(purge, upload_dir)
        except Exception as exc:
            print(f"[envois] ménage impossible : {type(exc).__name__}: {exc}")
        await asyncio.sleep(every_s)


def _pending(upload_dir: Path, user_id: int) -> list[tuple[float, Path, int]]:
    """(dernière activité, fichier, octets encore attendus) des envois du compte, du plus ancien au plus récent."""
    rows = []
    for part in folder(upload_dir, user_id).glob("*.part"):
        try:
            info = part.stat()
            size = int(json.loads(part.with_suffix(".json").read_text(encoding="utf-8"))["size"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        rows.append((info.st_mtime, part, max(0, size - info.st_size)))
    return sorted(rows, key=lambda row: row[0])


def open_upload(upload_dir: Path, user_id: int, name: str, size: int, modified: int, max_bytes: int) -> dict:
    """Commence un envoi, ou retrouve celui du même fichier : ``received`` = octets déjà sur le serveur."""
    from services.upload_guard import DISK_RESERVE_BYTES, _size
    name = str(name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()[:255]
    if not name:
        raise UploadProblem(400, "Nom de fichier manquant.")
    if size <= 0:
        raise UploadProblem(400, "Le fichier vidéo importé est vide.")
    if size > max_bytes:
        raise UploadProblem(413, f"Vidéo trop volumineuse (max {max_bytes // 1024 ** 2} Mo par fichier).")
    purge(upload_dir)
    key = key_for(name, size, modified)
    part, meta = _paths(upload_dir, user_id, key)
    with _LOCK:
        pending = [row for row in _pending(upload_dir, user_id) if row[1] != part]
        while len(pending) >= MAX_PENDING:
            _, old, _ = pending.pop(0)
            old.unlink(missing_ok=True)
            old.with_suffix(".json").unlink(missing_ok=True)
        received = part.stat().st_size if part.is_file() and meta.is_file() else 0
        recent = time.time() - 3600
        expected = size - received + sum(missing for stamp, _, missing in pending if stamp >= recent)
        part.parent.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(part.parent).free
        if expected and expected + DISK_RESERVE_BYTES > free:
            raise UploadProblem(507, f"Espace disque insuffisant sur le serveur : il reste {_size(free)} pour "
                                     f"{_size(expected)} à recevoir. Supprime d’anciens matchs avec vidéo, ou importe "
                                     "des fichiers plus légers.")
        if not received:
            part.write_bytes(b"")
            meta.write_text(json.dumps({"name": name, "size": size}, ensure_ascii=True), encoding="utf-8")
        else:
            os.utime(part)
    return {"id": key, "received": received, "size": size, "chunk": CHUNK_BYTES}


def append_chunk(upload_dir: Path, user_id: int, key: str, offset: int, data: bytes) -> dict:
    """Ajoute un morceau à la suite. ``offset`` différent de ce qui est reçu : 409 avec la bonne position."""
    from services.upload_guard import DISK_FULL_MESSAGE, is_disk_full
    part, meta = _read(upload_dir, user_id, key)
    busy = str(part)
    with _LOCK:
        if busy in _BUSY:  # morceau précédent (connexion perdue côté navigateur) encore en cours d'écriture
            raise UploadProblem(409, "Un morceau de ce fichier est en cours d’écriture.", part.stat().st_size)
        _BUSY.add(busy)
    try:
        received = part.stat().st_size
        if offset != received:
            raise UploadProblem(409, "Reprise à une autre position.", received)
        if received + len(data) > int(meta["size"]):
            raise UploadProblem(400, "Le fichier envoyé est plus long qu’annoncé : choisis-le de nouveau.")
        try:
            with part.open("ab") as out:
                out.write(data)
        except OSError as exc:
            try:
                os.truncate(part, received)  # jamais de morceau à moitié écrit
            except OSError:
                pass
            if is_disk_full(exc):
                raise UploadProblem(507, DISK_FULL_MESSAGE) from exc
            raise
        return {"id": key, "received": received + len(data), "size": int(meta["size"])}
    finally:
        with _LOCK:
            _BUSY.discard(busy)


class ReceivedFile:
    """Fichier entièrement reçu, présenté comme un ``UploadFile`` ; ``move_to`` évite une seconde copie sur le disque."""
    content_type = None

    def __init__(self, path: Path, filename: str, size: int):
        self.path, self.filename, self.size = path, filename, size
        self._handle = None

    @property
    def file(self):
        """Lecture seule, pour comparer des fichiers avant de les ranger (``duplicate_streams``)."""
        if self._handle is None:
            self._handle = self.path.open("rb")
        return self._handle

    def move_to(self, target: Path) -> None:
        if self._handle is not None:  # Windows : un fichier ouvert ne se déplace pas
            self._handle.close()
            self._handle = None
        try:
            os.replace(self.path, target)
        except FileNotFoundError:
            raise UploadProblem(409, "Ce fichier vient déjà d’être utilisé (double envoi du formulaire ?).") from None
        self.path.with_suffix(".json").unlink(missing_ok=True)

    def put_back(self, target: Path) -> None:
        """Import refusé (partie en double, son seul…) : le fichier reçu est gardé, il n'aura pas à être renvoyé."""
        self.path.with_suffix(".json").write_text(json.dumps({"name": self.filename, "size": self.size},
                                                             ensure_ascii=True), encoding="utf-8")
        os.replace(target, self.path)
        os.utime(self.path)


def received_files(upload_dir: Path, user_id: int, keys) -> list[ReceivedFile]:
    files = []
    for key in dict.fromkeys(keys if isinstance(keys, (list, tuple)) else ()):
        part, meta = _read(upload_dir, user_id, key)
        size = part.stat().st_size
        if size != int(meta["size"]):
            raise UploadProblem(400, f"« {meta['name']} » n’est pas entièrement envoyé "
                                     f"({100 * size // max(1, int(meta['size']))} %) : renvoie le formulaire, l’envoi "
                                     "reprendra où il s’est arrêté.")
        files.append(ReceivedFile(part, meta["name"], size))
    return files
