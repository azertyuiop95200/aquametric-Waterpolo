"""P1-846 : routes de l'envoi de vidéos par morceaux (voir ``services/resumable_upload.py``)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

import premium_ingest_routes as ingest
from db import get_db
from services import resumable_upload as store

router = APIRouter()


class NewUpload(BaseModel):
    name: str = Field(min_length=1, max_length=1000)
    size: int = Field(ge=0, le=2 ** 53)
    modified: int = Field(default=0, ge=-(2 ** 53), le=2 ** 53)


def _answer(problem: store.UploadProblem) -> JSONResponse:
    body = {"detail": problem.message}
    if problem.received is not None:
        body["received"] = problem.received
    return JSONResponse(body, status_code=problem.status)


def _user_id(request: Request, db: Session = Depends(get_db)) -> int:
    return ingest._user(request, db).id


@router.post("/api/envois")
def begin_upload(body: NewUpload, user_id: int = Depends(_user_id)):
    from pathlib import Path
    suffix = Path(body.name).suffix.lower()
    if suffix not in ingest.ALLOWED_VIDEO_EXTENSIONS:  # refusé avant d'envoyer plusieurs Go
        raise HTTPException(status_code=400, detail=ingest.video_format_message(suffix))
    try:
        return store.open_upload(ingest.UPLOAD_DIR, user_id, body.name, body.size, body.modified, ingest.MAX_UPLOAD_BYTES)
    except store.UploadProblem as problem:
        return _answer(problem)


@router.put("/api/envois/{key}")
async def send_chunk(key: str, offset: int, request: Request, user_id: int = Depends(_user_id)):
    data = bytearray()
    async for piece in request.stream():
        data += piece
        if len(data) > store.MAX_CHUNK_BYTES:
            raise HTTPException(status_code=413, detail="Morceau trop volumineux.")
    try:
        return await run_in_threadpool(store.append_chunk, ingest.UPLOAD_DIR, user_id, key, offset, bytes(data))
    except store.UploadProblem as problem:
        return _answer(problem)
