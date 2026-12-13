"""P2-339 : suppression d'un match par son propriétaire (lignes de la base + fichiers propres au match).

Avant : aucun moyen de retirer un match (mauvais fichier importé, essai, doublon) ; la liste « Vos matchs » et les
bilans de saison les gardaient pour toujours. Ici :

- toutes les lignes liées au match sont retrouvées par les clés étrangères déclarées (``Base.metadata``), y compris
  les lignes de second rang (contextes d'événements, candidats d'analyse autonome, images de vision) : une table
  ajoutée plus tard est couverte sans retoucher ce module ;
- seuls les fichiers rangés dans ``UPLOAD_DIR`` / ``EVIDENCE_DIR`` et qu'AUCUN autre match ne référence sont effacés
  (vidéo importée, parties en attente d'assemblage, preuves, sessions de capture navigateur du match) ; un chemin hors
  de ces dossiers n'est jamais touché.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from sqlalchemy import delete, select

from db import Base


def _children(table):
    out = []
    for other in Base.metadata.sorted_tables:
        for fk in other.foreign_keys:
            if fk.column.table is table:
                out.append((other, fk))
    return out


def _delete_rows(db, table, clause, depth: int = 0) -> int:
    """Supprime les lignes de ``table`` vérifiant ``clause`` et, d'abord, toutes celles qui en dépendent."""
    if depth > 8:  # garde-fou contre un cycle de clés étrangères
        raise RuntimeError("Dépendances trop profondes pour supprimer le match.")
    removed = 0
    for child, fk in _children(table):
        values = [v for v in db.execute(select(fk.column).where(clause)).scalars().all() if v is not None]
        if values:
            removed += _delete_rows(db, child, fk.parent.in_(values), depth + 1)
    removed += db.execute(delete(table).where(clause)).rowcount or 0
    return removed


def _roots() -> list[Path]:
    from analysis_product_routes import EVIDENCE_DIR, UPLOAD_DIR
    return [Path(UPLOAD_DIR).resolve(), Path(EVIDENCE_DIR).resolve()]


def _inside(path: Path, roots: list[Path]) -> bool:
    return any(path == root or root in path.parents for root in roots)


def _resolve(name: str, roots: list[Path]) -> Path | None:
    raw = (name or "").strip()
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = roots[0] / path.name  # vidéos importées : nom simple rangé dans UPLOAD_DIR
    try:
        path = path.resolve()
    except (OSError, RuntimeError):
        return None
    return path if _inside(path, roots) and path != roots[0] and path not in roots else None


def _file_candidates(db, match, roots) -> set[Path]:
    from models import MediaArtifact
    names = [match.video_path or ""]
    names += [p or "" for p in db.scalars(select(MediaArtifact.file_path).where(MediaArtifact.match_id == match.id))]
    found = {p for p in (_resolve(n, roots) for n in names) if p is not None}
    upload = roots[0]
    for pattern in (f"u{int(match.owner_id)}_t{int(match.team_id)}_m{int(match.id)}_parts*",):
        found.update(p.resolve() for p in upload.glob(pattern) if p.is_file())
    return found


def _still_used(db, match_id: int, roots) -> set[Path]:
    from models import Match, MediaArtifact
    names = list(db.scalars(select(Match.video_path).where(Match.id != match_id)))
    names += list(db.scalars(select(MediaArtifact.file_path).where(MediaArtifact.match_id != match_id)))
    return {p for p in (_resolve(n or "", roots) for n in names) if p is not None}


def _capture_dirs(match, roots) -> list[Path]:
    base = roots[0] / ".browser_capture_sessions"
    if not base.is_dir():
        return []
    return [p for p in base.glob(f"u{int(match.owner_id)}_m{int(match.id)}_*") if p.is_dir()]


def delete_match(db, match) -> dict:
    """Supprime ``match`` (déjà vérifié comme appartenant à l'utilisateur) et ses fichiers propres. Renvoie un bilan."""
    from models import Match
    roots = _roots()
    files = _file_candidates(db, match, roots) - _still_used(db, match.id, roots)
    dirs = _capture_dirs(match, roots)
    matches = Base.metadata.tables[Match.__tablename__]
    match_id = int(match.id)
    db.expunge(match)
    try:
        rows = _delete_rows(db, matches, matches.c.id == match_id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    removed_files = 0
    for path in files:  # après le commit : un échec de la base ne laisse jamais un match sans sa vidéo
        try:
            if path.is_file():
                path.unlink()
                removed_files += 1
        except OSError:
            pass
    for folder in dirs:
        shutil.rmtree(folder, ignore_errors=True)
    return {"rows": rows, "files": removed_files, "capture_dirs": len(dirs)}
