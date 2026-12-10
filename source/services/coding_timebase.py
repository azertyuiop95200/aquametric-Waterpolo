"""P1-318 : codage fait sur le lecteur YouTube, puis fichier vidéo importé pour le même match.

Les instants vidéo (video_s) des actions codées avant l'import se rapportent à la chronologie du (des) lien(s) YouTube.
Le fichier importé peut commencer ailleurs (avant-match, coupure de réalisation, parties de longueurs différentes) :
ces instants ne sont ni recalés ni devinés. Ils sont présentés « à vérifier » tant que ces actions restent dans le
codage, et retirés du suivi vidéo (3D des tirs), qui les apparierait à des images du fichier importé. Exception : les
durées de tous les liens étaient relevées et la vidéo importée a la même durée (± 1 s) = même vidéo, rien à signaler.
"""
from __future__ import annotations

import csv
import io
import json
import math

SAME_DURATION_TOLERANCE_S = 1.0


def _video_s(value) -> float | None:
    try:
        v = float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and v >= 0 else None


def row_key(row: dict) -> str | None:
    v = _video_s(row.get("video_s"))
    if v is None:
        return None
    parts = [str(row.get(k) or "").strip().lower() for k in ("periode", "chrono", "equipe", "joueur", "type", "issue")]
    return "|".join(parts + [f"{v:.1f}"])


def _rows(csv_text: str) -> list[dict]:
    return [dict(r) for r in csv.DictReader(io.StringIO(csv_text or ""))]


def event_keys(csv_text: str) -> set[str]:
    return {k for k in (row_key(r) for r in _rows(csv_text)) if k}


def record_on_attach(db, match, owner_id: int) -> bool:
    """À appeler AVANT de remplacer la source vidéo par le fichier importé. True si une base de temps est notée."""
    from match_stats_models import MatchCodingTimebase, MatchStatCoding
    from services import youtube_parts as yp
    from match_stats_models import MatchYoutubeParts
    if getattr(match, "video_path", None):
        return False
    parts_row = db.query(MatchYoutubeParts).filter_by(match_id=match.id).first()
    parts = yp.loads(parts_row.parts_json) if parts_row else []
    if not parts and "youtu" not in str(getattr(match, "video_url", "") or "").lower():
        return False
    coding = db.query(MatchStatCoding).filter_by(match_id=match.id).first()
    keys = event_keys(coding.csv_text) if coding else set()
    if not keys:
        return False
    durations = [yp.valid_duration(p.get("duration_s")) for p in parts]
    total = round(sum(durations), 3) if durations and all(d is not None for d in durations) else None
    row = db.query(MatchCodingTimebase).filter_by(match_id=match.id).first()
    if row is None:
        row = MatchCodingTimebase(match_id=match.id, owner_id=owner_id)
        db.add(row)
    row.keys_json = json.dumps(sorted(keys))
    row.link_duration_s = total
    return True


def flagged_keys(db, match, csv_text: str, video_duration: float | None = None) -> set[str]:
    """Clés des actions du codage actuel dont l'instant vient encore du lien YouTube (vide = rien à signaler)."""
    from match_stats_models import MatchCodingTimebase
    if not (getattr(match, "video_source", None) == "upload" and getattr(match, "video_path", None)):
        return set()
    row = db.query(MatchCodingTimebase).filter_by(match_id=match.id).first()
    if row is None:
        return set()
    try:
        recorded = set(json.loads(row.keys_json or "[]"))
    except (TypeError, ValueError):
        return set()
    link = row.link_duration_s
    if link and video_duration and abs(float(link) - float(video_duration)) <= SAME_DURATION_TOLERANCE_S:
        return set()
    return recorded & event_keys(csv_text)


def strip_flagged(csv_text: str, keys: set[str]) -> str:
    """Même CSV, video_s vidé sur les actions signalées (pour le suivi vidéo : aucune image du fichier appariée)."""
    if not keys or not csv_text:
        return csv_text
    reader = csv.DictReader(io.StringIO(csv_text))
    fields = reader.fieldnames or []
    if "video_s" not in fields:
        return csv_text
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for row in reader:
        if row_key(row) in keys:
            row["video_s"] = ""
        writer.writerow(row)
    return out.getvalue()


def notice_text(count: int) -> str:
    if count <= 0:
        return ""
    many = count > 1
    return (f"{count} action{'s' if many else ''} codée{'s' if many else ''} sur le lien YouTube avant l'import du fichier "
            f"vidéo : {'leurs' if many else 'son'} instant{'s' if many else ''} vidéo se rapporte{'nt' if many else ''} "
            "à la vidéo YouTube, pas forcément au fichier importé (début ou coupures différents). À vérifier avec "
            "« Revoir » ; non utilisé{} pour la 3D des tirs du suivi vidéo. Pour les recaler : resynchroniser dans "
            "« Coder le match » ou réimporter le fichier de codage en « Remplacer le codage ».".format("s" if many else ""))
