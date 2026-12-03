"""Checkpoint every continuous video segment; retry only unfinished segments."""
from __future__ import annotations
from services.video_action_provider import video_workers

import hashlib
import json
import math
import os
import tempfile
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from threading import Lock

from sqlalchemy import select
from models import VideoActionAnalysis
from services.browser_capture_media import ffprobe_video, normalize_browser_capture
from services.media import _run_ffmpeg
from services.video_action_provider import VideoActionError, analyze_video_segment, provider_configuration
from services.video_action_schema import VERSION, SegmentObservation

_WORK_LOCK = Lock()
_ENCODE_LOCK = Lock()
SEGMENT_SECONDS = 60.0


def segment_plan(duration: float, capture_state: dict | None = None) -> tuple[list[dict], float]:
    if not math.isfinite(duration) or not 0 < duration <= 8 * 3600:
        raise VideoActionError("media_duration", "La durée de la vidéo ne peut pas être vérifiée (limite : 8 h).")
    state = capture_state or {}
    start = float(state.get("source_start_second") or 0)
    end = float(state.get("source_duration_seconds") or duration)
    rate = float(state.get("playback_rate") or 1)
    panes = int(state.get("parallel_segments") or 1)
    if (not all(math.isfinite(v) for v in (start, end, rate)) or
            not 0 <= start < end <= 8 * 3600 or not 1 <= rate <= 4 or panes not in {1, 2, 4}):
        raise VideoActionError("capture_mapping", "La chronologie de la capture ne peut pas être vérifiée.")
    span = (end - start) / panes
    plan = []
    for pane in range(panes):
        pane_start = start + pane * span
        available = min(span, duration * rate)
        offset = 0.0
        while offset < available - .05:
            core_start, core_end = pane_start + offset, pane_start + min(available, offset + SEGMENT_SECONDS)
            first, last = max(pane_start, core_start - 2), min(pane_start + available, core_end + 2)
            plan.append({"index": len(plan), "pane": pane, "panes": panes, "rate": rate,
                         "start": core_start, "end": core_end, "clip_start": first, "clip_end": last,
                         "capture_start": (first - pane_start) / rate,
                         "capture_duration": (last - first) / rate, "status": "pending"})
            offset += SEGMENT_SECONDS
    return plan, end - start


def encode_segment(source: Path, target: Path, segment: dict, timeout: float) -> None:
    filters = []
    pane = segment["pane"]
    if segment["panes"] == 2:
        filters.append(f"crop=trunc(iw/4)*2:trunc(ih/2)*2:{'iw/2' if pane else '0'}:0")
    elif segment["panes"] == 4:
        filters.append(f"crop=trunc(iw/4)*2:trunc(ih/4)*2:{'iw/2' if pane % 2 else '0'}:{'ih/2' if pane >= 2 else '0'}")
    filters += [f"setpts={segment['rate']:.6f}*(PTS-STARTPTS)",
                "scale=w='trunc(min(960,iw)/2)*2':h=-2", "fps=8"]
    _run_ffmpeg(["-ss", f"{segment['capture_start']:.3f}", "-t", f"{segment['capture_duration']:.3f}",
                 "-i", str(source), "-map", "0:v:0", "-an", "-vf", ",".join(filters),
                 "-c:v", "libx264", "-threads", "1", "-preset", "veryfast", "-crf", "22",
                 "-maxrate", "1200k", "-bufsize", "2400k", "-pix_fmt", "yuv420p",
                 "-movflags", "+faststart", str(target)], timeout=max(1, int(timeout)))
    meta = ffprobe_video(target)
    expected = segment["clip_end"] - segment["clip_start"]
    if not meta.get("ok") or meta["duration"] < expected - max(.75, expected * .03):
        raise VideoActionError("short_media", "La séquence est tronquée ; sa couverture n’est pas validée.")


def normalize_observations(payload: dict, segment: dict) -> dict:
    payload = SegmentObservation.model_validate(payload).model_dump()
    events = []
    ignored = {"replays": 0, "overlap": 0, "duplicates": 0, "unreadable_scene": 0, "out_of_clip": 0}
    for event in payload["actions"]:
        # R25 : une action incohérente est écartée seule (et comptée), au lieu de faire rejeter
        # toute la séquence et toutes ses autres actions valides.
        if payload["scene"] in {"not_water_polo", "unreadable"}:
            ignored["unreadable_scene"] += 1
            continue
        relative = event["second"]
        if relative >= segment["clip_end"] - segment["clip_start"] + .15:
            ignored["out_of_clip"] += 1
            continue
        if event["is_replay"]:
            ignored["replays"] += 1
            continue
        second = relative + segment["clip_start"]
        # Only the owning core segment contributes a count, despite overlapping context.
        if not segment["start"] <= second < segment["end"]:
            ignored["overlap"] += 1
            continue
        event["second"] = round(second, 3)
        event["segment_index"] = segment["index"]
        # Literal duplicates are safely removed; close-in-time shots or passes
        # from different players must not be collapsed into one event.
        signature = (event["second"], event["event_type"], event["side"], event["cap_number"])
        # Keep incompatible receiver evidence for the canonical reducer to
        # reject, rather than silently accepting the first observation.
        duplicates = [e for e in events if (e["second"], e["event_type"], e["side"], e["cap_number"]) == signature]
        if duplicates and not any(e.get("receiver_cap_number") is not None and event.get("receiver_cap_number") is not None and e["receiver_cap_number"] != event["receiver_cap_number"] for e in duplicates):
            ignored["duplicates"] += 1
            continue
        events.append(event)
    from services.ball_control import normalize_control_intervals
    try:
        payload["ball_control"] = normalize_control_intervals(payload.get("ball_control", []), segment, payload["scene"])
    except ValueError as exc:
        raise VideoActionError("invalid_control_interval", "Intervalle de contrôle hors séquence ou incohérent.") from exc
    from services.lineup_exposure import normalize_lineups
    try:
        payload["lineups"] = normalize_lineups(payload.get("lineups", []), segment, payload["scene"])
    except ValueError as exc:
        raise VideoActionError("invalid_lineup_interval", "Composition ou bornes vidéo incohérentes.") from exc
    payload["actions"] = sorted(events, key=lambda e: e["second"])
    readings = []
    for r in payload.get("scoreboard", []) or []:
        if r.get("second") is None or r["second"] > segment["clip_end"] - segment["clip_start"] + .15:
            continue
        absolute = round(r["second"] + segment["clip_start"], 3)
        if segment["start"] - 1 <= absolute < segment["end"] + 1:
            readings.append({**r, "second": absolute, "segment_index": segment["index"]})
    payload["scoreboard"] = sorted(readings, key=lambda r: r["second"])
    payload["ignored"] = ignored
    return payload


def _segment_work(source, segment, team, opponent, deadline):
    try:
        with tempfile.TemporaryDirectory(prefix="aquametric-actions-") as folder:
            target = Path(folder) / "segment.mp4"
            with _ENCODE_LOCK:
                remaining = deadline - time.monotonic()
                if remaining < 10:
                    raise VideoActionError("budget", "Limite de temps atteinte ; les séquences restantes pourront être reprises.")
                encode_segment(source, target, segment, timeout=min(45, remaining - 5))
            remaining = deadline - time.monotonic()
            if remaining < 5:
                raise VideoActionError("budget", "Limite de temps atteinte ; les séquences restantes pourront être reprises.")
            kind = segment.get("pass")
            if kind == "focus":
                from services.video_action_provider import analyze_focus_clip
                target_info = segment.get("target") or {}
                local = max(0.0, float(target_info.get("second", segment["clip_start"])) - segment["clip_start"])
                reading = analyze_focus_clip(target, team=team, opponent=opponent, target=target_info,
                                             local_second=local, timeout=min(45, remaining))
                return {"status": "complete", "result": {"scene": "water_polo", "pass": "focus", "focus": reading,
                        "actions": [], "scoreboard": [], "summary": "Lecture ciblée du bonnet"}}
            payload = analyze_video_segment(target, team=team, opponent=opponent, timeout=min(75, remaining), kind=kind)
            result = normalize_observations(payload, segment)
            if kind:
                from services.specialist_passes import filter_pass_actions
                result["actions"] = filter_pass_actions(kind, result["actions"])
                result["pass"] = kind
            return {"status": "complete", "result": result}
    except VideoActionError as exc:
        return {"status": "failed", "error_code": exc.code, "error": str(exc)}
    except Exception:
        # Exceptions may contain a provider request or local path. Never put
        # those raw exceptions in an owner-visible report.
        return {"status": "failed", "error_code": "processing", "error": "Cette séquence n’a pas pu être traitée ; elle pourra être reprise."}


def _save(db, run, plan):
    run.segments_json = json.dumps(plan, ensure_ascii=False)
    run.updated_at = time.time()
    db.add(run)
    db.commit()


def run_video_actions(db, match, source: Path, *, capture_state: dict | None = None, budget_seconds=None):
    source = Path(source)
    config = provider_configuration()
    stat = source.stat() if source.is_file() else None
    identity = [VERSION, match.owner_id, match.id, str(source), stat.st_size if stat else 0,
                stat.st_mtime_ns if stat else 0, config["model"], match.team.name, match.opponent,
                {key: (capture_state or {}).get(key) for key in ("source_start_second", "source_duration_seconds", "playback_rate", "parallel_segments")}]
    fingerprint = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    # One orchestrator/encoder per small Render instance. Worker threads only
    # handle independent inference calls, never share SQLAlchemy sessions.
    with _WORK_LOCK:
        run = db.scalar(select(VideoActionAnalysis).where(VideoActionAnalysis.fingerprint == fingerprint))
        if not run:
            run = VideoActionAnalysis(match_id=match.id, fingerprint=fingerprint, model=config["model"],
                                      source_kind="browser_capture" if capture_state else "upload", source_path=str(source))
            db.add(run)
            db.commit()
        if run.status == "complete":
            return run
        plan = json.loads(run.segments_json or "[]")
        if not config["configured"]:
            run.status, run.message = "not_configured", config["message"]
            _save(db, run, plan)
            return run
        try:
            run.status, run.message = "running", "Préparation des séquences vidéo et vérification de leur durée."
            _save(db, run, plan)
            if not plan:
                meta = ffprobe_video(source)
                if not meta.get("ok") and source.is_file():
                    # MediaRecorder WebM may omit duration entirely, especially
                    # on native Render without ffprobe. Recover real metadata
                    # from a remux/re-encode; never use the claimed match length.
                    source, meta = normalize_browser_capture(source, source.parent / f"actions-normalized-{run.id}", fast_analysis=True)
                    run.source_path = str(source)
                if not meta.get("ok"):
                    raise VideoActionError("source_unavailable", "Le fichier vidéo reçu n’est plus disponible ou sa durée est illisible.")
                plan, duration = segment_plan(meta["duration"], capture_state)
                # R25 : passes spécialisées (sanctions, passes de balle) sur les mêmes séquences.
                from services.specialist_passes import plan_extra_passes
                plan = plan_extra_passes(plan)
                run.duration_seconds = duration
            elif run.source_path and Path(run.source_path).is_file():
                source = Path(run.source_path)
            run.status, run.message = "running", "Reconnaissance des actions dans les séquences vidéo."
            _save(db, run, plan)
            try:
                budget = float(budget_seconds if budget_seconds is not None else os.getenv("AQUAMETRIC_VIDEO_BUDGET_SECONDS", "420"))
            except ValueError:
                budget = 420
            budget = min(600, max(10, budget)) if math.isfinite(budget) else 420
            deadline = time.monotonic() + budget
            stop = False
            from services.specialist_passes import focus_enabled, focus_segments
            for phase in ("plan", "focus"):
              if phase == "focus":
                  # R25 : lecture ciblée des bonnets autour des moments clés (fichier lu à vitesse 1).
                  simple = plan and all(s.get("rate", 1) == 1 and s.get("panes", 1) == 1 for s in plan)
                  if stop or not simple or not focus_enabled() or any(s.get("pass") == "focus" for s in plan):
                      if not any(s.get("pass") == "focus" and s.get("status") != "complete" for s in plan):
                          break
                  else:
                      plan.extend(focus_segments(plan, run.duration_seconds))
              pending = iter(s for s in plan if s.get("status") != "complete")
              with ThreadPoolExecutor(max_workers=video_workers(), thread_name_prefix="video-actions") as pool:
                active = {}
                while True:
                    while not stop and len(active) < 2 and time.monotonic() < deadline - 5:
                        segment = next(pending, None)
                        if segment is None:
                            break
                        segment["status"] = "running"
                        active[pool.submit(_segment_work, source, dict(segment), match.team.name, match.opponent, deadline)] = segment
                    if not active:
                        break
                    done, _ = wait(active, timeout=5, return_when=FIRST_COMPLETED)
                    for future in done:
                        segment = active.pop(future)
                        for key in ("error", "error_code", "result"):
                            segment.pop(key, None)
                        segment.update(future.result())
                        if segment.get("error_code") in {"credentials", "quota", "not_configured", "budget"}:
                            stop = True
                    _save(db, run, plan)  # heartbeat and per-segment checkpoint
            core = [s for s in plan if s.get("pass") != "focus"]     # extraits ciblés : complément
            completed = sum(s["status"] == "complete" for s in core)
            run.status = "complete" if completed == len(core) and core else ("partial" if completed else "failed")
            run.message = (f"{completed}/{len(core)} séquences traitées. Les statistiques automatiques restent des estimations à contrôler."
                           if completed else "Aucune séquence d’actions exploitable. Consulter la cause et reprendre le traitement.")
        except VideoActionError as exc:
            run.status, run.message = "failed", str(exc)
        except Exception:
            db.rollback()
            run.status, run.message = "failed", "Le traitement s’est interrompu. Les séquences déjà enregistrées sont conservées."
        _save(db, run, plan)
        return run
