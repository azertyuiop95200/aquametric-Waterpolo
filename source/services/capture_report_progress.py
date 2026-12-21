"""Owner-scoped report progress without exposing capture tokens or paths."""
from __future__ import annotations

import json
import time
from pathlib import Path


def latest_capture_root(match, base: Path | None = None) -> Path | None:
    if base is None:
        from analysis_product_routes import CAPTURE_SESSION_ROOT
        base = CAPTURE_SESSION_ROOT
    roots = []
    for path in Path(base).glob(f"u{int(match.owner_id)}_m{int(match.id)}_*"):
        token = path.name.rsplit("_", 1)[-1]
        if len(token) != 32 or any(c not in "0123456789abcdef" for c in token):
            continue
        try:
            roots.append(((path / "progress.json").stat().st_mtime, path))
        except OSError:
            pass
    return max(roots, default=(0, None), key=lambda row: row[0])[1]


def _waiting_message(db, match_id: int) -> str:
    """Message de l'analyse encore en attente (nombre d'analyses avant elle), « » dès qu'elle a démarré."""
    from sqlalchemy import select
    from models import AnalysisJob
    job = db.scalar(select(AnalysisJob).where(AnalysisJob.match_id == match_id, AnalysisJob.stage == "video_workflow")
                    .order_by(AnalysisJob.id.desc()))
    return str(job.message or "") if job is not None and job.status == "queued" else ""


def in_analysis_slot(root_value, fn):
    """P1-847 : tâche lourde d'une capture (vérification, extraits) menée à son tour, dans la même file que les analyses
    de fichiers (P1-845). L'attente est écrite dans l'état de la capture : la page le dit, et une attente de plus de
    10 min ne passe pas pour un « Traitement interrompu »."""
    from services.capture_state_io import write_state_atomic
    root = Path(root_value)

    def note(message: str) -> None:
        try:
            state = json.loads((root / "progress.json").read_text(encoding="utf-8"))
            if message:
                state.update(wait_message=message, media_updated_at=time.time())
            elif state.pop("wait_message", None):
                state["media_updated_at"] = time.time()
            else:
                return
            write_state_atomic(root, state)
        except (OSError, ValueError, AttributeError):
            pass  # état absent ou illisible : l'attente n'est pas affichée, le travail se fait quand même

    def run(*args, **kwargs):
        from services.analysis_slots import analysis_slot, waiting_message
        with analysis_slot(lambda ahead: note(waiting_message(ahead))):
            note("")
            return fn(*args, **kwargs)

    run.__name__ = getattr(fn, "__name__", "in_analysis_slot")
    run.__wrapped__ = fn
    return run


def report_progress(match, *, root: Path | None = None, now: float | None = None, db=None) -> dict:
    root = root or latest_capture_root(match)
    result = {"active": False, "enrichment_status": "", "media_status": "", "media_clips": 0,
              "media_targets": 0, "retry_available": False, "stale": False, "revision": ""}
    if db is not None:
        from services.video_action_report import run_progress
        from video_action_routes import workflow_active
        result["actions"] = run_progress(db, match)
        result["workflow_active"] = workflow_active(db, match.id)
        result["active"] = result["actions"]["active"] or result["workflow_active"]
        result["workflow_message"] = _waiting_message(db, match.id) if result["workflow_active"] else ""  # P1-845
    if root is None:
        return result
    try:
        state = json.loads((root / "progress.json").read_text(encoding="utf-8"))
        marker_path = root / ".v16-report-ready.json"
        marker = json.loads(marker_path.read_text(encoding="utf-8")) if marker_path.exists() else {}
        # Terminal OCR markers win over delayed upload progress; clip progress
        # is written only to progress.json after the verifier has finished.
        enrichment = marker.get("enrichment_status") or state.get("enrichment_status", "")
        media = state.get("media_status", "")
        updated = float(state.get("media_updated_at") or state.get("v16_report_published_at")
                        or (root / "progress.json").stat().st_mtime)
        stale = (time.time() if now is None else now) - updated > 600
        active = not stale and (enrichment in {"queued", "running"} or media in {"queued", "running"})
        result.update(active=active or result["active"], enrichment_status=enrichment, media_status=media,
                      media_clips=int(state.get("media_clips") or 0),
                      media_targets=int(state.get("media_targets") or 0), stale=stale,
                      retry_available=not active and (root / "capture.webm").is_file())
        result["revision"] = json.dumps([enrichment, media, result["media_clips"], stale,
                                        marker.get("scoreboard_observations", 0)], separators=(",", ":"))
        if active and state.get("wait_message"):  # P1-847
            result["workflow_message"] = result.get("workflow_message") or str(state["wait_message"])
    except (OSError, ValueError, TypeError):
        pass
    return result
