"""Public YouTube -> Gemini Interactions, direct URL, per-clip validated actions.

Google's video understanding guide explicitly supports a public YouTube URI
as a video input, optionally with static start_offset/end_offset. No scraping,
YouTube cookie theft, cross-site fetch, downloaded copies or bypass of login.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, FIRST_COMPLETED, wait
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

import httpx
from sqlalchemy import select

from models import VideoActionAnalysis
from services.video_action_provider import VideoActionError, provider_configuration, request_gemini_interaction
from services.video_action_runner import normalize_observations
from services.video_action_schema import VERSION, SegmentObservation, extraction_prompt, discipline_prompt, DISCIPLINE_TYPES

DURATION_LIMIT = 4 * 60 * 60
# Longueur d'une séquence envoyée au modèle. Offre gratuite : les limites portent sur le
# NOMBRE de requêtes (par minute et par jour, par projet) ; 120 s divise par deux le nombre
# de requêtes d'un match. Réglable sans code : AQUAMETRIC_VIDEO_SEGMENT_SECONDS (30 à 300).
SEGMENT_SECONDS = max(30, min(300, int(float(__import__("os").getenv("AQUAMETRIC_VIDEO_SEGMENT_SECONDS", "60")))))
import os as _os
# Durée maximale d'un traitement en arrière-plan. Avec la limite gratuite de 5 requêtes/min,
# un match de 73 min demande environ 15 à 20 min : l'ancien plafond de 340 s s'arrêtait à mi-course.
AUTO_BUDGET_SECONDS = float(_os.getenv("AQUAMETRIC_VIDEO_RUN_BUDGET", "5400"))
_YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def canonical_public_youtube(url: str) -> str:
    """Only well-formed YouTube IDs on exact allow-listed hosts.

    Never pass a user-supplied generic URL to an outbound AI provider.
    """
    try:
        parsed = urlparse((url or "").strip())
    except ValueError:
        raise ValueError("URL YouTube invalide.") from None
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port:
        raise ValueError("Lien YouTube public HTTPS obligatoire.")
    identifier = ""
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        if parsed.path == "/watch":
            identifiers = parse_qs(parsed.query).get("v", [])
            identifier = identifiers[0] if len(identifiers) == 1 else ""
        elif parsed.path.startswith(("/shorts/", "/live/", "/embed/")):
            identifier = parsed.path.strip("/").split("/")[1] if len(parsed.path.strip("/").split("/")) == 2 else ""
    elif host == "youtu.be":
        identifier = parsed.path.strip("/")
    if not _YOUTUBE_ID.fullmatch(identifier):
        raise ValueError("Lien YouTube non reconnu ou identifiant de vidéo invalide.")
    return "https://www.youtube.com/watch?v=" + identifier


def action_plan(duration: float, start: float = 0.0, end: float | None = None) -> list[dict]:
    try:
        duration, start = float(duration), float(start)
        end = duration if end is None else float(end)
    except (TypeError, ValueError):
        raise ValueError("Durée ou intervalle invalide.") from None
    from math import isfinite
    if (not all(isfinite(v) for v in (duration,start,end))
            or not 0 < duration <= DURATION_LIMIT or not 0 <= start < end <= duration
            or end-start < 5):
        raise ValueError("Intervalle vidéo invalide ou supérieur à 4 heures.")
    plan=[]
    index=0
    pos=start
    while pos < end - 0.001:
        boundary=min(end,pos+SEGMENT_SECONDS)
        plan.append({
            "index":index, "start":round(pos,3), "end":round(boundary,3),
            "clip_start":round(pos,3),"clip_end":round(boundary,3),
            "status":"pending", "pane":0, "panes":1, "rate":1.0,
            "capture_start":round(pos,3), "capture_duration":round(boundary-pos,3),
        })
        index+=1
        pos=boundary
    if _os.getenv("AQUAMETRIC_DISCIPLINE_PASS","0")=="1":
        # Seconde passe ciblée sur les sanctions (exclusions, penalties, fautes), mêmes intervalles.
        for main in list(plan):
            plan.append(dict(main,index=index,status="pending",**{"pass":"discipline"}))
            index+=1
    return plan


def run_fingerprint(match, url: str, duration: float, start: float, end: float) -> str:
    identity=["direct-youtube-actions-v1",VERSION,match.id,match.owner_id,
        url,round(duration,3),round(start,3),round(end,3),
        provider_configuration()["model"],match.team.name,match.opponent]
    return hashlib.sha256(json.dumps(identity,ensure_ascii=False).encode()).hexdigest()


def prepare_run(db, match, duration: float, *,start=0.0, end=None, video_url: str | None = None) -> tuple[VideoActionAnalysis, bool]:
    # A match may consist of several independent public YouTube quarter clips.
    # Keep a distinct fingerprint/clock for each source video.
    url=canonical_public_youtube(video_url or match.video_url)
    config=provider_configuration()
    if not config["configured"]:
        raise VideoActionError("not_configured",config["message"])
    if not os.getenv("GEMINI_API_KEY","").strip():
        # R22 : seul Gemini lit un lien YouTube. Les moteurs d'images ont besoin des pixels.
        raise VideoActionError("youtube_needs_gemini",
            "Sans clé Gemini, un lien YouTube s'analyse par la capture d'onglet (Studio sur ordinateur) "
            "ou en important le fichier MP4 : les moteurs d'images gratuits prennent alors le relais.")
    actual_end=float(duration if end is None else end)
    plan=action_plan(duration,start,actual_end)
    fingerprint=run_fingerprint(match,url,duration,start,actual_end)
    run=db.scalar(select(VideoActionAnalysis).where(VideoActionAnalysis.fingerprint==fingerprint))
    now=time.time()
    if run:
        if run.status=="complete":
            return run, False
        if run.status in {"running","queued"} and now-float(run.updated_at or 0)<480:
            return run, False
        old=json.loads(run.segments_json or "[]")
        if len(old)!=len(plan):
            raise VideoActionError("plan_changed","Le plan de traitement existant ne correspond plus aux informations vidéo.")
        for i,entry in enumerate(old):
            if entry.get("status")=="complete":
                plan[i]=entry
            # Any stale 'running' is reattempted; completed clips are retained.
        run.segments_json=json.dumps(plan,ensure_ascii=False)
        run.status="queued"
        run.message="Reprise des séquences YouTube non traitées."
    else:
        run=VideoActionAnalysis(match_id=match.id,fingerprint=fingerprint,model=config["model"],
            source_kind="youtube_direct",source_path=url,status="queued",
            segments_json=json.dumps(plan,ensure_ascii=False),duration_seconds=actual_end-start,
            message="Analyse directe des images YouTube publiques en attente.")
        db.add(run)
    run.updated_at=now
    db.commit()
    db.refresh(run)
    return run, True


def _extract_observation(payload: dict) -> dict:
    if not isinstance(payload,dict) or payload.get("status")!="completed":
        raise VideoActionError("invalid_response","Le moteur n’a pas confirmé la fin de la séquence YouTube.")
    text=payload.get("output_text") or "".join(
        part.get("text","") for step in payload.get("steps",[])
        if step.get("type")=="model_output"
        for part in step.get("content",[]) if part.get("type")=="text"
    )
    from services.video_action_schema import parse_segment_observation
    try:
        parsed,dropped=parse_segment_observation(text)
        if dropped:
            parsed["summary"]=(parsed.get("summary","")+f" [{dropped} élément(s) non conforme(s) écarté(s)]")[:1400]
        return parsed
    except (ValueError,TypeError,AttributeError):
        excerpt=" ".join((text or "").split())[:160]
        raise VideoActionError("invalid_response","La réponse du moteur vidéo ne contient pas d'actions validables"
                               +(f" (début de réponse : {excerpt})" if excerpt else " (réponse vide)")) from None


def analyze_public_youtube_segment(url: str, segment: dict, *,team: str, opponent: str,
                                   timeout: float=85) -> dict:
    config=provider_configuration()
    if not config["configured"]:
        raise VideoActionError("not_configured",config["message"])
    canonical=canonical_public_youtube(url)
    start,end=segment["clip_start"],segment["clip_end"]
    # Passe sanctions : 1 image/s suffit (gestes arbitraux lents) et divise les jetons par deux.
    processing={"type":"static","start_offset":float(f"{start:g}"),"end_offset":float(f"{end:g}"),
                "fps":1.0 if segment.get("pass")=="discipline" else 2.0}
    discipline=segment.get("pass")=="discipline"
    prompt=(discipline_prompt(team,opponent) if discipline else extraction_prompt(team,opponent))+(
        "\nLa vidéo distante n'est analysée que de "+f"{start:g}s à {end:g}s. "
        "Les timestamps de la réponse doivent être LOCAUX à cette sélection (0 à "
        +f"{end-start:g} secondes), pas les secondes absolues de YouTube. "
        "N'ajoute aucune action sans preuve visible ; si la vidéo est inaccessible "
        "ou privée, retourne scene='unreadable', actions=[]."
    )
    body={"model":config["model"],"store":False,
        "input":[{"type":"video","uri":canonical,"processing":processing},
                 {"type":"text","text":prompt}],
        "generation_config":{"max_output_tokens":min(64000,int(16000*max(1.0,(end-start)/60)))},
        "response_format":{"type":"text","mime_type":"application/json",
            "schema":SegmentObservation.model_json_schema()}}
    try:
        response=request_gemini_interaction(body,timeout)
        if response.status_code!=200:
            from services.video_action_provider import provider_error_detail
            detail=provider_error_detail(response)
            low=detail.lower()
            suffix=f" (HTTP {response.status_code} : {detail})" if detail else f" (HTTP {response.status_code})"
            if response.status_code in {401,403} and not any(t in low for t in ("youtube","video","private","unlisted")):
                raise VideoActionError("credentials","Le fournisseur vidéo refuse la clé ou les droits du compte"+suffix)
            if response.status_code==429 or "quota" in low or "rate limit" in low:
                raise VideoActionError("quota","Quota du moteur vidéo dépassé : les minutes déjà traitées sont conservées"+suffix)
            if response.status_code==404 and "model" in low:
                raise VideoActionError("model","Modèle vidéo introuvable pour cette clé ; régler AQUAMETRIC_VIDEO_MODEL"+suffix)
            if response.status_code in {400,403,404,422} and any(t in low for t in (
                    "youtube","private","unlisted","not accessible","unavailable","permission","access")):
                raise VideoActionError("youtube_unavailable",
                    "Le fournisseur ne peut pas lire cette vidéo YouTube publique"+suffix)
            if response.status_code in {400,404,422}:
                raise VideoActionError("request_rejected","Requête refusée par le moteur vidéo"+suffix)
            raise VideoActionError("provider","Le fournisseur vidéo a répondu par une erreur"+suffix)
        result=normalize_observations(_extract_observation(response.json()),segment)
        if discipline:
            # Les tirs ne sont gardés que s'il s'agit d'un penalty : les autres sont déjà dans la passe principale.
            result["actions"]=[a for a in result["actions"] if a["event_type"] in DISCIPLINE_TYPES and (
                a["event_type"] not in {"goal","shot_on_target","shot_off_target","shot_blocked","shot_unknown"}
                or a.get("shot_type")=="penalty" or a.get("zone")=="penalty")]
            result["pass"]="discipline"
        return result
    except VideoActionError:
        raise
    except httpx.TimeoutException:
        raise VideoActionError("timeout","La reconnaissance YouTube a dépassé le délai autorisé.") from None
    except (httpx.HTTPError,ValueError,TypeError):
        raise VideoActionError("connection","Erreur de communication avec le moteur vidéo direct.") from None


def _single_interval(url, segment, team, opponent, deadline):
    try:
        seconds=deadline-time.monotonic()
        if seconds<15:
            raise VideoActionError("budget","Temps de traitement atteint : les autres séquences restent à reprendre.")
        result=analyze_public_youtube_segment(url,segment,team=team,opponent=opponent,
                                             timeout=min(85,seconds-3))
        return {"status":"complete","result":result}
    except VideoActionError as exc:
        return {"status":"failed","error_code":exc.code,"error":str(exc)}
    except Exception:
        return {"status":"failed","error_code":"provider","error":"Séquence YouTube non analysable ; réessaie ou importe un MP4."}


def run_direct_youtube_actions(match_id: int, run_id: int):
    from db import SessionLocal
    from models import Match
    with SessionLocal() as db:
        run=db.get(VideoActionAnalysis,run_id)
        match=db.get(Match,match_id)
        if not run or not match or run.match_id!=match.id or run.source_kind!="youtube_direct":
            return
        plan=json.loads(run.segments_json or "[]")
        run.status="running"
        run.message="Vidéo YouTube publique transmise au modèle par intervalles ; comptage provisoire."
        run.updated_at=time.time()
        db.commit()
        deadline=time.monotonic()+AUTO_BUDGET_SECONDS
        stopped=False
        try:
            # Two independent segments at once; only this orchestrator writes
            # the SQLAlchemy session. Each provider call receives no DB handle.
            with ThreadPoolExecutor(max_workers=2,thread_name_prefix="youtube-direct") as pool:
                active={}
                todo=iter(s for s in plan if s["status"]!="complete")
                while True:
                    while not stopped and len(active)<2 and deadline-time.monotonic()>20:
                        seg=next(todo,None)
                        if seg is None:
                            break
                        seg["status"]="running"
                        active[pool.submit(_single_interval,run.source_path,dict(seg),
                            match.team.name,match.opponent,deadline)]=seg
                    if not active:
                        break
                    done,_=wait(active,timeout=6,return_when=FIRST_COMPLETED)
                    for future in done:
                        seg=active.pop(future)
                        seg.pop("result",None);seg.pop("error_code",None);seg.pop("error",None)
                        seg.update(future.result())
                        if seg.get("error_code") in {"credentials","quota","youtube_unavailable","budget","model","request_rejected"}:
                            stopped=True
                    run.segments_json=json.dumps(plan,ensure_ascii=False)
                    run.updated_at=time.time()
                    db.commit()
            completed=sum(s["status"]=="complete" for s in plan)
            run.status="complete" if completed==len(plan) and plan else "partial" if completed else "failed"
            run.message=f"{completed}/{len(plan)} intervalles YouTube traités. Détections provisoires à contrôler."
            first_error=next((s.get("error") for s in plan if s.get("status")=="failed" and s.get("error")),None)
            if first_error and completed<len(plan):
                run.message+=f" Première erreur : {first_error}"
        except Exception:
            db.rollback()
            run.status="partial" if any(s.get("status")=="complete" for s in plan) else "failed"
            run.message="Analyse YouTube interrompue ; conserve les intervalles déjà traités et relance."
        run.updated_at=time.time()
        run.segments_json=json.dumps(plan,ensure_ascii=False)
        db.commit()
