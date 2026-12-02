"""Moteur d'analyse sans Gemini (R22) : images extraites de la vidéo -> API vision gratuites.

Gemini est le seul service gratuit qui lit une vidéo (et un lien YouTube) directement. Les
autres API gratuites lisent des IMAGES. On extrait donc une image toutes les 2 s de chaque
séquence, on les assemble en mosaïques de 6 vues (3 × 2, ordre de lecture) et on envoie les
mosaïques à une API compatible OpenAI. Plusieurs fournisseurs gratuits sont essayés à la suite :
quand l'un atteint son quota, le suivant prend le relais.

Fournisseurs (activés si la clé est présente dans l'environnement du serveur) :
  NVIDIA_API_KEY      -> build.nvidia.com (≈40 requêtes/min)
  GROQ_API_KEY        -> console.groq.com (5 images max par requête)
  MISTRAL_API_KEY     -> console.mistral.ai (offre gratuite)
  OPENROUTER_API_KEY  -> openrouter.ai (modèles « :free », ~50 requêtes/jour)
Ordre : AQUAMETRIC_VISION_PROVIDERS (par défaut « nvidia,groq,mistral,openrouter »).
Modèle de chaque fournisseur réglable : AQUAMETRIC_<NOM>_MODEL.

Limite assumée : une image toutes les 2 s voit moins qu'une vidéo (gestes rapides, ballon) ;
le recalage sur le tableau de score et les déductions (auto_consistency, auto_derived)
compensent une partie. Aucune clé n'est écrite dans les journaux ni les rapports.
"""
from __future__ import annotations

import base64
import logging
import os
import subprocess
import tempfile
import time
from pathlib import Path

import httpx

LOG = logging.getLogger("aquametric.frames")

PROVIDERS = {
    "nvidia": {"url": "https://integrate.api.nvidia.com/v1/chat/completions", "key": "NVIDIA_API_KEY",
               "model": "meta/llama-3.2-90b-vision-instruct", "max_images": 5},
    "groq": {"url": "https://api.groq.com/openai/v1/chat/completions", "key": "GROQ_API_KEY",
             "model": "qwen/qwen3.6-27b", "max_images": 5},
    "mistral": {"url": "https://api.mistral.ai/v1/chat/completions", "key": "MISTRAL_API_KEY",
                "model": "pixtral-large-latest", "max_images": 8},
    "openrouter": {"url": "https://openrouter.ai/api/v1/chat/completions", "key": "OPENROUTER_API_KEY",
                   "model": "openrouter/free", "max_images": 5},
}
STEP_SECONDS = float(os.getenv("AQUAMETRIC_FRAME_STEP", "2") or 2)
TILE_COLS, TILE_ROWS = 3, 2
_EXHAUSTED: dict[str, float] = {}       # fournisseur -> fin de pause (monotonic)


ALIASES = {"NVIDIA_API_KEY": ("NVIDIA_KEY", "NVIDIA_NIM_API_KEY"), "GROQ_API_KEY": ("GROQ_KEY",),
           "MISTRAL_API_KEY": ("MISTRAL_KEY",), "OPENROUTER_API_KEY": ("OPENROUTER_KEY",)}


def _key_value(name: str) -> str:
    """Valeur de la clé, sous son nom officiel ou un nom voisin saisi dans Render."""
    for candidate in (name,) + ALIASES.get(name, ()):
        value = os.getenv(candidate, "").strip()
        if value:
            return value
    return ""


def configured_providers() -> list[dict]:
    order = [p.strip() for p in os.getenv("AQUAMETRIC_VISION_PROVIDERS", "nvidia,groq,mistral,openrouter").split(",") if p.strip()]
    out = []
    for name in order:
        spec = PROVIDERS.get(name)
        if not spec or not _key_value(spec["key"]):
            continue
        out.append({**spec, "name": name, "model": os.getenv(f"AQUAMETRIC_{name.upper()}_MODEL", spec["model"])})
    return out


def frame_engine_ready() -> bool:
    return bool(configured_providers())


def build_mosaics(clip: Path, folder: Path, step: float = STEP_SECONDS, width: int = 480) -> list[tuple[Path, list[float]]]:
    """Mosaïques JPEG de TILE_COLS × TILE_ROWS images prises toutes les ``step`` secondes.
    Renvoie [(chemin, [secondes locales de chaque case])]."""
    from services.media import ffmpeg_executable
    per = TILE_COLS * TILE_ROWS
    pattern = folder / "mosaic_%03d.jpg"
    cmd = [ffmpeg_executable(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(clip),
           "-vf", f"fps=1/{step:g},scale={int(width)}:-2,tile={TILE_COLS}x{TILE_ROWS}:padding=4:color=black",
           "-q:v", "4", str(pattern)]
    subprocess.run(cmd, check=True, timeout=60, capture_output=True)
    mosaics = sorted(folder.glob("mosaic_*.jpg"))
    return [(m, [round((i * per + k) * step, 1) for k in range(per)]) for i, m in enumerate(mosaics)]


def frames_prompt(team: str, opponent: str, cells: list[list[float]], kind: str | None = None) -> str:
    from services.video_action_schema import COMPACT_FORMAT
    from services.specialist_passes import prompt_for
    layout = "; ".join(f"image {i + 1} = vues à {', '.join(f'{t:g}' for t in ts)} s" for i, ts in enumerate(cells))
    return (prompt_for(kind, team, opponent)
            + "\nIMPORTANT : tu ne reçois pas une vidéo mais des MOSAÏQUES d'images fixes extraites de la "
              f"séquence, {TILE_COLS} colonnes × {TILE_ROWS} lignes, lues de gauche à droite puis de haut en bas, "
              f"une vue toutes les {STEP_SECONDS:g} s. {layout}. Le champ second est le temps de la vue "
              "concernée (ou entre deux vues pour une action qui se déroule entre elles). Une action n'est "
              "retenue que si les vues successives la montrent (ex. ballon au fond du but, gardienne qui "
              "capte, arbitre qui montre la zone d'exclusion). Lis le tableau de score dès qu'il est visible.\n"
            + COMPACT_FORMAT)


def _post(provider: dict, prompt: str, images: list[Path], timeout: float) -> httpx.Response:
    content = [{"type": "text", "text": prompt}] + [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode()}}
        for p in images]
    body = {"model": provider["model"], "temperature": 0.1, "max_tokens": 6000,
            "messages": [{"role": "user", "content": content}]}
    headers = {"Authorization": "Bearer " + _key_value(provider["key"])}
    with httpx.Client(timeout=timeout) as client:
        return client.post(provider["url"], headers=headers, json=body)


def focus_frames_text(clip: Path, prompt: str, *, timeout: float = 45) -> str:
    """Lecture ciblée d'un bonnet (R25) : une vue toutes les 0,75 s sur l'extrait court."""
    from services.video_action_provider import VideoActionError
    providers = [p for p in configured_providers() if _EXHAUSTED.get(p["name"], 0) <= time.monotonic()]
    if not providers:
        raise VideoActionError("quota", "Aucun moteur d'images disponible pour la lecture des bonnets.")
    with tempfile.TemporaryDirectory(prefix="aquametric-focus-") as folder:
        try:
            mosaics = build_mosaics(clip, Path(folder), step=0.75, width=720)   # numéros : plus de pixels
        except (subprocess.SubprocessError, OSError) as exc:
            raise VideoActionError("media", "Images de l'extrait non extraites.") from exc
        if not mosaics:
            raise VideoActionError("media", "Aucune image extraite de l'extrait.")
        layout = "; ".join(f"image {i + 1} = vues à {', '.join(f'{t:g}' for t in ts)} s" for i, (_, ts) in enumerate(mosaics))
        text = (prompt + f"\nTu reçois des MOSAÏQUES d'images fixes ({TILE_COLS} × {TILE_ROWS}, lecture de gauche à "
                f"droite puis de haut en bas), une vue toutes les 0,75 s : {layout}.")
        for provider in providers:
            try:
                response = _post(provider, text, [m for m, _ in mosaics[: provider["max_images"]]], min(60, timeout))
            except httpx.HTTPError:
                continue
            if response.status_code == 429:
                _EXHAUSTED[provider["name"]] = time.monotonic() + (3600 if "day" in response.text.lower() else 65)
                continue
            if response.status_code != 200:
                continue
            try:
                content = response.json()["choices"][0]["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError):
                continue
            if isinstance(content, list):
                content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
            return content
    raise VideoActionError("provider", "Les moteurs d'images n'ont pas pu lire le bonnet.")


def analyze_frames(clip: Path, *, team: str, opponent: str, timeout: float = 75, kind: str | None = None) -> dict:
    """Même contrat que analyze_video_segment : renvoie une SegmentObservation validée."""
    from services.video_action_provider import VideoActionError
    from services.video_action_schema import parse_segment_observation
    providers = [p for p in configured_providers() if _EXHAUSTED.get(p["name"], 0) <= time.monotonic()]
    if not providers:
        raise VideoActionError("not_configured" if not configured_providers() else "quota",
                               "Aucun moteur d'images disponible (clé absente ou quotas atteints).")
    deadline = time.monotonic() + timeout
    with tempfile.TemporaryDirectory(prefix="aquametric-frames-") as folder:
        try:
            mosaics = build_mosaics(clip, Path(folder))
        except (subprocess.SubprocessError, OSError) as exc:
            raise VideoActionError("media", "Images de la séquence non extraites.") from exc
        if not mosaics:
            raise VideoActionError("media", "Aucune image extraite de la séquence.")
        last = "provider"
        for provider in providers:
            batch = mosaics[: provider["max_images"]]   # 5 mosaïques × 6 vues × 2 s = 60 s
            prompt = frames_prompt(team, opponent, [cells for _, cells in batch], kind)
            remaining = deadline - time.monotonic()
            if remaining < 8:
                raise VideoActionError("budget", "Temps de traitement atteint.")
            try:
                response = _post(provider, prompt, [m for m, _ in batch], min(70, remaining))
            except httpx.HTTPError:
                last = "connection"
                continue
            if response.status_code == 429:
                _EXHAUSTED[provider["name"]] = time.monotonic() + (3600 if "day" in response.text.lower() else 65)
                LOG.warning("Images : quota atteint pour %s, fournisseur suivant", provider["name"])
                last = "quota"
                continue
            if response.status_code in {401, 403}:
                _EXHAUSTED[provider["name"]] = time.monotonic() + 6 * 3600
                last = "credentials"
                continue
            if response.status_code != 200:
                last = "provider"
                continue
            try:
                text = response.json()["choices"][0]["message"]["content"]
                if isinstance(text, list):
                    text = "".join(part.get("text", "") for part in text if isinstance(part, dict))
                parsed, dropped = parse_segment_observation(text)
            except (ValueError, KeyError, IndexError, TypeError):
                last = "invalid_response"
                continue
            parsed["summary"] = (f"[{provider['name']} · images] " + parsed.get("summary", ""))[:1400]
            return parsed
    raise VideoActionError(last, "Les moteurs d'images n'ont pas pu analyser cette séquence ; elle reste à reprendre.")
