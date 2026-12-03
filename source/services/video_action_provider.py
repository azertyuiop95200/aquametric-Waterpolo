"""Small stateless Gemini video adapter. No credentials reach reports or logs."""
from __future__ import annotations

import base64
import logging
import os
import re
from pathlib import Path

import httpx
from services.video_action_schema import SegmentObservation, extraction_prompt


class VideoActionError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def provider_configuration() -> dict:
    enabled = os.getenv("AQUAMETRIC_VIDEO_ACTIONS", "").lower() in {"1", "true", "on"}
    gemini = bool(os.getenv("GEMINI_API_KEY", "").strip())
    from services.frame_vision_provider import frame_engine_ready
    # R22 : Gemini OU au moins un moteur d'images gratuit (NVIDIA, Groq, Mistral, OpenRouter).
    key_present = gemini or frame_engine_ready()
    return {"enabled": enabled, "configured": enabled and key_present,
            "availability_code": "ready" if enabled and key_present else ("missing_key" if not key_present else "disabled"),
            "model": os.getenv("AQUAMETRIC_VIDEO_MODEL", "gemini-3.8-flash"),
            "message": ("Reconnaissance des actions activée." if enabled and key_present else
                        "La reconnaissance des actions n’est pas activée sur ce serveur. "
                        "L’administrateur doit connecter le moteur vidéo ; le score OCR seul ne mesure pas les actions.")}


LOG = logging.getLogger("aquametric.video")
_SECRET = re.compile(r"(AIza|AQ\.)[A-Za-z0-9_\-\.]{10,}|key=[^&\s\"]+", re.I)
# Format des bornes d'intervalle accepté par l'API, appris à la première réponse.
# Constaté en production (30/11/2026) : l'API refuse les bornes numériques et accepte "60s".
_OFFSET_STYLE = {"value": os.getenv("AQUAMETRIC_VIDEO_OFFSET_STYLE", "string")}
# Modèle actif : bascule automatique quand le modèle principal est saturé (HTTP 503/500/502/504).
_MODEL_STATE = {"active": None, "exhausted": {}}  # modèle -> heure (monotonic) de fin d'épuisement
OVERLOAD = {500, 502, 503, 504}

import threading as _threading
_RATE = {"rpm": float(os.getenv("AQUAMETRIC_VIDEO_RPM", "0") or 0), "next": 0.0}
_RATE_LOCK = _threading.Lock()


def video_workers() -> int:
    """Séquences envoyées en même temps au moteur vidéo (R27 : 3 au lieu de 2).
    Le régulateur _pace() apprend la limite par minute et espace les requêtes : plus de fils
    ne provoque pas de refus en rafale. Réglable sur Render : AQUAMETRIC_VIDEO_WORKERS."""
    try:
        return max(1, min(8, int(os.getenv("AQUAMETRIC_VIDEO_WORKERS", "3"))))
    except ValueError:
        return 3


def _pace() -> None:
    """Espace les requêtes selon la limite par minute connue (offre gratuite : 5/min)."""
    import time as _t
    with _RATE_LOCK:
        if _RATE["rpm"] <= 0:
            return
        now = _t.monotonic()
        wait = _RATE["next"] - now
        _RATE["next"] = max(now, _RATE["next"]) + 60.0 / _RATE["rpm"] + 0.5
    if wait > 0:
        _t.sleep(wait)


def _per_minute_limit(detail: str) -> tuple[float | None, float]:
    """« limit: 5 requests per minute … retry in 33s » -> (5, 33). Limite journalière -> (None, 0)."""
    low = detail.lower()
    if any(k in low for k in ("per day", "daily", "per-day", "perday", "requests per day")):
        return None, 0.0
    # R20 : un 429 sans mention explicite de limite journalière est une limite par minute
    # (requêtes OU jetons par minute) : on attend, on ne déclare pas le modèle épuisé.
    m = re.search(r"limit:\s*(\d+)\s*requests?\s*per\s*minute", low)
    r = re.search(r"retry in\s*([\d.]+)\s*s", low)
    rpm = float(m.group(1)) if m else 5.0
    return rpm, min(65.0, float(r.group(1)) + 1.0) if r else 30.0


def fallback_models() -> list[str]:
    raw = os.getenv("AQUAMETRIC_VIDEO_MODEL_FALLBACKS", "gemini-3-flash-preview,gemini-2.5-flash,gemini-3.1-flash-lite")
    return [m.strip() for m in raw.split(",") if m.strip()]


def provider_error_detail(response: httpx.Response, limit: int = 240) -> str:
    """Extrait lisible et sans secret de la réponse d'erreur du fournisseur."""
    text = ""
    try:
        data = response.json()
        err = data.get("error", data) if isinstance(data, dict) else data
        text = err.get("message", "") if isinstance(err, dict) else str(err)
    except Exception:
        text = response.text or ""
    text = _SECRET.sub("[masqué]", " ".join(str(text).split()))
    return text[:limit]


def _offset(value, style):
    return float(f"{value:g}") if style == "number" else f"{value:g}s"


def _restyle_offsets(body: dict, style: str) -> dict | None:
    changed = False
    new = dict(body)
    new_input = []
    for part in body.get("input", []):
        if isinstance(part, dict) and isinstance(part.get("processing"), dict):
            proc = dict(part["processing"])
            for key in ("start_offset", "end_offset"):
                if key in proc:
                    raw = proc[key]
                    seconds = float(str(raw).rstrip("s")) if isinstance(raw, (int, float, str)) else None
                    if seconds is not None:
                        proc[key] = _offset(seconds, style)
                        changed = True
            part = dict(part, processing=proc)
        new_input.append(part)
    new["input"] = new_input
    return new if changed else None


def request_gemini_interaction(body: dict, timeout: float) -> httpx.Response:
    """Modèle saturé : une nouvelle tentative différée, puis les modèles de secours
    (AQUAMETRIC_VIDEO_MODEL_FALLBACKS). Le modèle qui répond devient le modèle actif."""
    import time as _time
    now = _time.monotonic()
    models = [body.get("model")] + [m for m in fallback_models() if m != body.get("model")]
    # Quota journalier atteint pour un modèle : passer aux suivants (quotas distincts par modèle).
    models = [m for m in models if _MODEL_STATE["exhausted"].get(m, 0) <= now] or models
    if _MODEL_STATE["active"] in models:
        models.remove(_MODEL_STATE["active"])
        models.insert(0, _MODEL_STATE["active"])
    response = None
    for i, model in enumerate(models):
        attempt = dict(body, model=model)
        _pace()
        response = _request_with_format_fallbacks(attempt, timeout)
        for _ in range(3):
            # Limite par minute (offre gratuite) : attendre le délai indiqué, puis réessayer.
            if response.status_code != 429:
                break
            rpm, delay = _per_minute_limit(provider_error_detail(response, 4000))
            if rpm is None:
                break
            with _RATE_LOCK:
                _RATE["rpm"] = rpm if _RATE["rpm"] <= 0 else min(_RATE["rpm"], rpm)
            LOG.warning("Gemini : limite %.0f requêtes/min, nouvel essai dans %.0f s", rpm, delay)
            _time.sleep(delay)
            _pace()
            response = _request_with_format_fallbacks(attempt, timeout)
        if response.status_code == 429:
            rpm, _delay = _per_minute_limit(provider_error_detail(response, 4000))
            if rpm is None:                       # limite journalière : modèle épuisé jusqu'à demain
                _MODEL_STATE["exhausted"][model] = now + 6 * 3600
                LOG.warning("Gemini : quota journalier atteint pour %s, modèle suivant", model)
                continue
        if response.status_code in OVERLOAD and i == 0:
            _time.sleep(3)
            response = _request_with_format_fallbacks(attempt, timeout)
        if response.status_code not in OVERLOAD and not (response.status_code == 404 and "model" in provider_error_detail(response).lower()):
            if model != body.get("model") or _MODEL_STATE["active"]:
                _MODEL_STATE["active"] = model
                LOG.warning("Gemini : modèle actif %s", model)
            response.headers["x-aquametric-model"] = model
            return response
    return response


def _request_with_format_fallbacks(body: dict, timeout: float) -> httpx.Response:
    """Envoi avec reprises ciblées : format des bornes d'intervalle, puis schéma JSON.
    Chaque refus est journalisé (statut + extrait sans secret) pour un diagnostic exact."""
    styled = _restyle_offsets(body, _OFFSET_STYLE["value"])
    body = styled or body
    response = _request_gemini_interaction(body, timeout)
    if response.status_code == 400 and styled is not None:
        detail = provider_error_detail(response).lower()
        if any(t in detail for t in ("offset", "processing", "duration", "invalid value", "cannot parse", "invalid json")):
            other = "string" if _OFFSET_STYLE["value"] == "number" else "number"
            retry = _restyle_offsets(body, other)
            second = _request_gemini_interaction(retry, timeout)
            if second.status_code != 400 or "offset" not in provider_error_detail(second).lower():
                _OFFSET_STYLE["value"] = other
                LOG.warning("Gemini: format des bornes d'intervalle basculé sur %s", other)
            response = second
    if response.status_code != 200:
        LOG.warning("Gemini HTTP %s : %s", response.status_code, provider_error_detail(response))
    return response


def _request_gemini_interaction(body: dict, timeout: float) -> httpx.Response:
    """One bounded retry for API versions that reject full nested JSON Schema.

    Both responses still undergo the exact same local Pydantic validation.
    Never treat a HTTP 400 caused by an unreadable video as a schema error.
    """
    with httpx.Client(timeout=httpx.Timeout(timeout,connect=min(10,timeout)),
                      follow_redirects=False) as client:
        response=client.post("https://generativelanguage.googleapis.com/v1beta/interactions",
            headers={"x-goog-api-key":os.environ["GEMINI_API_KEY"]},json=body)
        if response.status_code==400:
            detail=(response.text or "")[:1400].lower()
            if any(token in detail for token in (
                "json schema", "json_schema", "response_format",
                "schema validation","unsupported schema","invalid schema",
                "specified schema", "too many states", "schema produces", "schema is too"
            )):
                smaller=dict(body)
                # A strict local parser still validates enum, timestamps,
                # confidences, and the entire structured answer after retry.
                smaller["response_format"]={"type":"text","mime_type":"application/json"}
                # Sans schéma imposé, rappeler explicitement la forme attendue.
                from services.video_action_schema import COMPACT_FORMAT
                smaller["input"]=list(body.get("input",[]))+[{"type":"text","text":COMPACT_FORMAT}]
                response=client.post("https://generativelanguage.googleapis.com/v1beta/interactions",
                    headers={"x-goog-api-key":os.environ["GEMINI_API_KEY"]},json=smaller)
        return response


def _prompt(kind, team, opponent):
    from services.specialist_passes import prompt_for
    return prompt_for(kind, team, opponent)


def gemini_ready() -> bool:
    return bool(os.getenv("GEMINI_API_KEY", "").strip())


def analyze_video_segment(path: Path, *, team: str, opponent: str, timeout: float = 75, kind: str | None = None) -> dict:
    """Gemini si disponible ; sinon, ou s'il échoue (quota, clé, erreur), moteur d'images.
    ``kind`` : passe spécialisée (None, "discipline", "passing") — R25."""
    config = provider_configuration()
    if not config["configured"]:
        raise VideoActionError("not_configured", config["message"])
    from services.frame_vision_provider import analyze_frames, frame_engine_ready
    if not gemini_ready():
        return analyze_frames(path, team=team, opponent=opponent, timeout=timeout, kind=kind)
    started = __import__("time").monotonic()
    try:
        return _analyze_with_gemini(path, team=team, opponent=opponent, timeout=timeout, kind=kind)
    except VideoActionError as exc:
        left = timeout - (__import__("time").monotonic() - started)
        if exc.code in {"quota", "credentials", "provider", "invalid_response", "model"} and frame_engine_ready() and left > 15:
            LOG.warning("Gemini indisponible (%s) : bascule sur le moteur d'images", exc.code)
            return analyze_frames(path, team=team, opponent=opponent, timeout=left, kind=kind)
        raise


def analyze_focus_clip(path: Path, *, team: str, opponent: str, target: dict, local_second: float,
                       timeout: float = 45) -> dict:
    """Extrait court autour d'un moment clé : lecture du seul numéro de bonnet (R25)."""
    from services.specialist_passes import focus_prompt, parse_focus
    prompt = focus_prompt(team, opponent, target, local_second)
    if gemini_ready():
        try:
            text = _gemini_clip_text(path, prompt, fps=5, timeout=timeout, max_tokens=1200)
            return parse_focus(text)
        except VideoActionError as exc:
            from services.frame_vision_provider import frame_engine_ready
            if exc.code not in {"quota", "credentials", "provider", "invalid_response", "model"} or not frame_engine_ready():
                raise
        except (ValueError, TypeError):
            raise VideoActionError("invalid_response", "Lecture ciblée du bonnet non exploitable.") from None
    from services.frame_vision_provider import focus_frames_text
    try:
        return parse_focus(focus_frames_text(path, prompt, timeout=timeout))
    except (ValueError, TypeError):
        raise VideoActionError("invalid_response", "Lecture ciblée du bonnet non exploitable.") from None


def _gemini_clip_text(path: Path, prompt: str, *, fps: int, timeout: float, max_tokens: int) -> str:
    config = provider_configuration()
    if not 0 < path.stat().st_size <= 14 * 1024 * 1024:
        raise VideoActionError("media_size", "Séquence absente ou trop volumineuse pour le moteur vidéo.")
    body = {"model": config["model"], "store": False,
            "input": [{"type": "video", "mime_type": "video/mp4",
                       "data": base64.b64encode(path.read_bytes()).decode("ascii"),
                       "processing": {"type": "static", "fps": fps}},
                      {"type": "text", "text": prompt}],
            "generation_config": {"max_output_tokens": max_tokens}}
    try:
        response = request_gemini_interaction(body, timeout)
    except httpx.TimeoutException:
        raise VideoActionError("timeout", "Le moteur vidéo n’a pas répondu à temps.") from None
    except httpx.HTTPError:
        raise VideoActionError("connection", "Connexion au moteur vidéo interrompue.") from None
    if response.status_code in {401, 403}:
        raise VideoActionError("credentials", "Le moteur vidéo refuse la clé ou les droits du serveur.")
    if response.status_code == 429:
        raise VideoActionError("quota", "Le quota du moteur vidéo est atteint.")
    if response.status_code != 200:
        raise VideoActionError("provider", f"Le moteur vidéo répond HTTP {response.status_code}.")
    payload = response.json()
    return payload.get("output_text") or "".join(
        part.get("text", "") for step in payload.get("steps", []) if step.get("type") == "model_output"
        for part in step.get("content", []) if part.get("type") == "text")


def _analyze_with_gemini(path: Path, *, team: str, opponent: str, timeout: float = 75, kind: str | None = None) -> dict:
    config = provider_configuration()
    if not 0 < path.stat().st_size <= 14 * 1024 * 1024:
        raise VideoActionError("media_size", "Séquence absente ou trop volumineuse pour le moteur vidéo.")
    body = {"model": config["model"], "store": False,
            "input": [{"type": "video", "mime_type": "video/mp4",
                       "data": base64.b64encode(path.read_bytes()).decode("ascii"),
                       "processing": {"type": "static", "fps": 4}},
                      {"type": "text", "text": _prompt(kind, team, opponent)}],
            "generation_config": {"max_output_tokens": 18000},
            "response_format": {"type": "text", "mime_type": "application/json",
                                "schema": SegmentObservation.model_json_schema()}}
    try:
        response = request_gemini_interaction(body, timeout)
        if response.status_code in {401, 403}:
            raise VideoActionError("credentials", "Le moteur vidéo refuse la clé ou les droits du serveur.")
        if response.status_code == 429:
            raise VideoActionError("quota", "Le quota du moteur vidéo est atteint. Les séquences terminées sont conservées.")
        if response.status_code != 200:
            raise VideoActionError("provider", f"Le moteur vidéo répond HTTP {response.status_code}. Les résultats déjà reçus sont conservés.")
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("status") != "completed":
            raise ValueError("incomplete interaction")
        output = "".join(part.get("text", "") for step in payload.get("steps", [])
                         if step.get("type") == "model_output" for part in step.get("content", [])
                         if part.get("type") == "text")
        # Validate locally as well. A malformed/truncated response must not
        # become a successful, empty segment or plausible invented totals.
        from services.video_action_schema import parse_segment_observation
        parsed, _dropped = parse_segment_observation(output)
        return parsed
    except VideoActionError:
        raise
    except httpx.TimeoutException:
        raise VideoActionError("timeout", "Le moteur vidéo n’a pas répondu à temps pour cette séquence.") from None
    except (ValueError, KeyError, TypeError, AttributeError):
        raise VideoActionError("invalid_response", "Réponse vidéo incomplète ou non conforme ; séquence à reprendre.") from None
    except httpx.HTTPError:
        raise VideoActionError("connection", "Connexion au moteur vidéo interrompue ; séquence à reprendre.") from None
