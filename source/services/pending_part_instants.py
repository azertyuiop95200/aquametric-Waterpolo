"""P2-1400 : instants vidéo d'un fichier de stats relatifs à une partie YouTube pas encore calée.

Match en plusieurs liens YouTube, fichier importé AVANT que la durée des liens précédents soit relevée (stats importées
à la création du match, ou import fait sans avoir ouvert chaque partie) : l'instant vidéo de ces lignes est retiré du
codage (P1-317 : décalage inconnu, jamais deviné). Avant, rien ne les recalait une fois les durées relevées : seul un
nouvel import « Remplacer » liait la vidéo, et rien ne le rappelait.

Ici, l'instant TEL QUE LE FICHIER LE DONNAIT (partie, instant dans la partie) est gardé à part avec l'action. Quand la
durée de toutes les parties précédentes est connue, il reçoit le décalage de sa partie (même calcul que l'import :
instant + début de la partie) — rien n'est deviné :
- l'action doit être retrouvée dans le codage actuel, sans instant vidéo, de façon UNIQUE (période, chrono, équipe,
  type, issue, puis joueuse) ; action modifiée, supprimée, déjà liée à la main, ou ambiguë = oubliée sans rien changer ;
- un instant plus long que sa partie n'est jamais posé (il tomberait dans la partie suivante) : gardé en attente et
  compté « à vérifier » ; tant que la durée de SA partie n'est pas relevée (sauf dernière partie), il attend aussi.
"""
from __future__ import annotations

import csv
import io
import json
import math
from datetime import datetime, timezone

MATCH_FIELDS = ("periode", "chrono", "equipe", "type", "issue")
TOLERANCE_S = 2.0  # même marge que VIDEO_END_TOLERANCE_S de l'import (P1-226)
MAX_ITEMS = 5000


def _norm(value) -> str:
    return str(value if value is not None else "").strip().lower()


def _relative(value) -> float | None:
    try:
        v = float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and v >= 0 else None


def clean_items(items) -> list[dict]:
    out = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        try:
            part = int(item.get("partie"))
        except (TypeError, ValueError):
            continue
        rel = _relative(item.get("video_rel"))
        if part < 2 or rel is None:
            continue
        clean = {k: str(item.get(k) or "").strip()[:80] for k in ("periode", "chrono", "equipe", "joueur", "type", "issue")}
        clean.update(partie=part, video_rel=round(rel, 3))
        out.append(clean)
    return out[:MAX_ITEMS]


def _row(db, match_id: int):
    from match_stats_models import MatchPendingPartInstants
    return db.query(MatchPendingPartInstants).filter_by(match_id=match_id).first()


def load(db, match_id: int) -> list[dict]:
    row = _row(db, match_id)
    if row is None:
        return []
    try:
        return clean_items(json.loads(row.items_json or "[]"))
    except (TypeError, ValueError):
        return []


def store(db, match, owner_id: int, items, *, replace: bool) -> None:
    """À appeler après un import : ``replace`` (« Remplacer ») oublie les instants en attente de l'ancien codage."""
    from match_stats_models import MatchPendingPartInstants
    kept = [] if replace else load(db, match.id)
    kept = clean_items(kept + list(items or []))
    row = _row(db, match.id)
    if not kept:
        if row is not None:
            db.delete(row)
        return
    if row is None:
        row = MatchPendingPartInstants(match_id=match.id, owner_id=owner_id)
        db.add(row)
    row.items_json = json.dumps(kept, ensure_ascii=False)
    row.updated_at = datetime.now(timezone.utc)


def _target(rows: list[dict], item: dict, used: set[int]) -> int | None:
    """Indice de l'UNIQUE action du codage sans instant vidéo qui correspond à ``item`` (sinon None)."""
    want = tuple(_norm(item.get(k)) for k in MATCH_FIELDS)
    found = [i for i, r in enumerate(rows) if i not in used and not _norm(r.get("video_s"))
             and tuple(_norm(r.get(k)) for k in MATCH_FIELDS) == want]
    if len(found) > 1:
        player = _norm(item.get("joueur"))
        found = [i for i in found if _norm(rows[i].get("joueur")) == player]
    return found[0] if len(found) == 1 else None


def _fmt(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".")


def recalibrate(db, match, parts: list[dict]) -> dict:
    """Pose les instants en attente dont la partie est désormais calée. Ne fait PAS de commit.

    Renvoie {"recales": n, "a_verifier": [messages], "en_attente": n restants non calés}."""
    from match_stats_models import MatchStatCoding
    from services import youtube_parts as yp
    result = {"recales": 0, "a_verifier": [], "en_attente": 0}
    items = load(db, match.id)
    if not items or getattr(match, "video_path", None):
        return result
    offsets = yp.offsets(parts)
    durations = [yp.valid_duration(p.get("duration_s")) for p in parts]
    coding = db.query(MatchStatCoding).filter_by(match_id=match.id).first()
    rows = [dict(r) for r in csv.DictReader(io.StringIO(coding.csv_text or ""))] if coding else []
    fields = list(csv.DictReader(io.StringIO(coding.csv_text or "")).fieldnames or []) if coding else []
    if not rows or "video_s" not in fields:
        store(db, match, match.owner_id, [], replace=True)
        return result
    keep, used = [], set()
    for item in items:
        part = item["partie"]
        if part > len(offsets):
            if part <= len(parts):
                keep.append(item)  # partie existante, toujours pas calée
            continue
        length = durations[part - 1] if part - 1 < len(durations) else None
        if length is None and part < len(parts):
            keep.append(item)  # P1-226 : durée de SA partie pas encore relevée -> impossible de vérifier qu'il y tient
            continue
        if length is not None and item["video_rel"] > length + TOLERANCE_S:
            keep.append(item)
            result["a_verifier"].append(
                f"période {item['periode']} {item['chrono']}, {item['type']} : instant {_fmt(item['video_rel'])} s au-delà "
                f"de la durée de la partie {part} ({_fmt(length)} s) — non posé, numéro de partie ou instant à vérifier")
            continue
        index = _target(rows, item, used)
        if index is None:
            continue  # action modifiée, supprimée, liée à la main ou ambiguë : rien n'est changé
        used.add(index)
        rows[index]["video_s"] = _fmt(item["video_rel"] + float(offsets[part - 1]))
        result["recales"] += 1
    result["en_attente"] = len(keep)
    store(db, match, getattr(coding, "owner_id", None) or match.owner_id, keep, replace=True)
    if result["recales"]:
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k) or "" for k in fields})
        coding.csv_text = buf.getvalue()
        coding.revision = (coding.revision or 0) + 1
        coding.updated_at = datetime.now(timezone.utc)
    return result
