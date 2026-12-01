"""URL analysis input V3: full-match scope by default.

A YouTube ``t=``/``start=`` marker is only a viewing cursor. Automatic analysis
must scan the whole source from 0:00 so early goals are never dropped. Trimming
is allowed only when the user explicitly chooses manual scope.
"""
from __future__ import annotations

from urllib.parse import urlencode

from fastapi import BackgroundTasks, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from db import get_db
from models import Match
from analysis_product_routes import _user
from analysis_input_routes_v2 import _free_team
from services.video import is_http_url, youtube_embed


def _scope_query(scope_mode: str, scope_start_second: float, scope_end_second: float) -> str:
    mode = (scope_mode or "auto").strip().lower()
    if mode not in {"auto", "single", "manual", "multiple"}:
        mode = "auto"

    if mode == "manual":
        start = max(0.0, float(scope_start_second or 0.0))
        end = max(0.0, float(scope_end_second or 0.0))
        if end and end <= start:
            end = 0.0
    else:
        # Auto/single/multiple always see the complete video. URL timestamps are
        # never interpreted as proof of a match boundary.
        start = 0.0
        end = 0.0

    return urlencode({"scope_mode": mode, "scope_start": f"{start:.3f}", "scope_end": f"{end:.3f}"})


def create_flexible_url_analysis(
    request: Request,
    background_tasks: BackgroundTasks,
    team_name: str = Form(""),
    opponent: str = Form(...),
    category: str = Form("Women"),
    competition: str = Form(""),
    match_date: str = Form(""),
    video_url: str = Form(...),
    input_device: str = Form("desktop"),
    scope_mode: str = Form("auto"),
    scope_start_second: float = Form(0.0),
    scope_end_second: float = Form(0.0),
    youtube_duration_minutes: float = Form(0.0, ge=0, le=240),
    db: Session = Depends(get_db),
):
    user = _user(request, db)
    from services.guest_ultimate import enforce_new_match_limit, guest_session
    enforce_new_match_limit(request, db, user)
    url = (video_url or "").strip()
    if not url or not is_http_url(url):
        raise HTTPException(status_code=400, detail="Un lien vidéo http/https valide est obligatoire.")
    opponent = (opponent or "").strip()[:160]
    if not opponent:
        raise HTTPException(status_code=400, detail="Le nom de l'adversaire est obligatoire.")

    if input_device not in {"desktop", "phone"}:
        raise HTTPException(status_code=400, detail="Mode d’appareil invalide.")

    team = _free_team(db, user, team_name, competition, category)
    match = Match(
        owner_id=user.id,
        team_id=team.id,
        opponent=opponent,
        competition=(competition or "")[:160],
        match_date=(match_date or "")[:32],
        video_source="youtube" if youtube_embed(url) else "url",
        video_url=url,
        video_path="",
        status="url_capture_required" if input_device == "desktop" and youtube_embed(url) else "source_link_saved",
    )
    db.add(match)
    db.commit()
    db.refresh(match)

    if match.video_source=="youtube":
        from services.video_action_provider import provider_configuration
        from services.guest_ultimate import paid_analysis_allowed
        if provider_configuration()["configured"] and paid_analysis_allowed(request, youtube_duration_minutes * 60):
            # A public YouTube URL can be analyzed without browser screen
            # capture. The user-supplied full video duration defines exactly
            # the intervals to request. If unknown, the report offers a form.
            if youtube_duration_minutes > 0:
                from services.youtube_direct_actions import prepare_run, run_direct_youtube_actions
                try:
                    run,scheduled=prepare_run(db,match,round(youtube_duration_minutes*60,3))
                    if scheduled:
                        background_tasks.add_task(run_direct_youtube_actions,match.id,run.id)
                except Exception as exc:
                    from services.video_action_provider import VideoActionError
                    if isinstance(exc, VideoActionError):
                        # Pas de clé Gemini : le dossier est créé, l'analyse passe par capture/import.
                        return RedirectResponse(f"/matches/{match.id}/analysis/result#directYoutubeAnalysis",status_code=303)
                    if not isinstance(exc, ValueError):
                        raise
                    # No guessed duration or fabricated analysis.
                    raise HTTPException(400,"La durée YouTube indiquée n'est pas valide.") from None
            return RedirectResponse(f"/matches/{match.id}/analysis/result#directYoutubeAnalysis",status_code=303)

    from services.guest_ultimate import full_guest
    if guest_session(request) and not full_guest(request):
        # Guests can view the embedded YouTube replay and tag verified events
        # in the Ultimate report; paid direct inference/capture is not started.
        match.status = "guest_link_saved"
        db.commit()
        return RedirectResponse(f"/matches/{match.id}/analysis/result", status_code=303)

    if input_device == "phone" or not youtube_embed(url):
        # Generic remote URLs cannot be played in the YouTube-only capture studio.
        # Keep their reference and expose a truthful, unmeasured report instead.
        return RedirectResponse(f"/matches/{match.id}/analysis/result", status_code=303)

    query = _scope_query(scope_mode, scope_start_second, scope_end_second)
    return RedirectResponse(f"/matches/{match.id}/analysis/browser-capture?{query}", status_code=303)
