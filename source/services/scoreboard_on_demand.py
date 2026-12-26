"""P1-1462 : relecture du tableau À LA DEMANDE sur la vidéo téléversée, aux instants qui en manquent.

L'analyse d'un fichier ne lit le bandeau qu'une centaine de fois (lectures régulières + affinage autour des buts) : sur
un match entier, une lecture « période + chrono » toutes les 12 à 55 s. Un événement importé daté par le seul temps
vidéo (timelines Sportscode / Nacsport, CSV ``video_s``) tombait alors loin de toute lecture et était rejeté.

Ici, pour un instant ``s`` sans lecture à moins de 8 s avant ET après, deux images sont relues (``s − 3`` et ``s + 3``)
avec les zones du bandeau de la première passe (``scoreboard_ocr.read_frame_observation``, comme
``scoreboard_refine.refine_video_observations``). Les lectures restent des lectures réelles : la période et le chrono
sont ensuite déduits par ``scoreboard_clock.clock_at`` avec ses règles (lectures proches et cohérentes), jamais
extrapolés. Nombre d'instants relus borné par import (``MAX_INSTANTS``) ; au-delà, les lignes restent rejetées avec
leur raison.
"""
from __future__ import annotations

import json
import logging
import math
import time
from pathlib import Path

log = logging.getLogger(__name__)

MAX_INSTANTS = 240     # instants relus par import (2 images chacun ; ~0,2–0,5 s par instant avec Tesseract en 480p)
MAX_SECONDS = 45.0     # P2-1465 : durée de relecture par import (une timeline de match entier : 150–300 lignes)
OFFSETS_S = (-3.0, 3.0)
PAIR_MIN_CONFIDENCE = 0.30  # deux relectures concordantes (voir ``corroborated``) : confiance Tesseract basse admise


def _fits_neighbours(pair, context) -> bool:
    """P1-1464 : paire faible confrontée aux lectures fiables de la MÊME période, avant et après (à toute distance) :
    le chrono ne remonte pas et ne descend pas plus vite que la vidéo. Une erreur de lecture systématique (même chiffre
    mal lu sur les deux images : « 7:23 » lu « 1:23 ») se confirme elle-même ; elle est écartée ici. Sans lecture fiable
    de la même période de part ou d'autre, rien ne confirme la paire : refusée."""
    from analytics.scoreboard_clock import _possible

    first, last = pair
    same = [r for r in (context or []) if r[1] == first[1]]
    before = [r for r in same if r[0] < first[0]]
    after = [r for r in same if r[0] > last[0]]
    if not before and not after:
        return False
    return (not before or _possible(before[-1], first)) and (not after or _possible(last, after[0]))


def corroborated(observations: list[dict], context=None) -> list[tuple[float, int, int]]:
    """Lectures [(seconde, période, chrono)] tirées des relectures d'UN instant.

    Lectures fiables (``usable_readings``) d'abord. Tesseract note souvent 0,39–0,44 des lectures pourtant exactes
    (« GRANVILLE 1-1LILLE Q1 0:16 », sonde du passage 543) : sous le seuil général de 0,45. Deux relectures de part
    et d'autre de l'instant, chacune à au moins 0,30, sont admises ensemble seulement si elles se confirment : même
    période et chrono compatible avec le temps écoulé entre les deux images (arrêté, ou qui tourne au rythme de la
    vidéo, à la tolérance des lectures entières près) ET compatibles avec les lectures fiables voisines de la même
    période (``context``, voir ``_fits_neighbours``). Une seule lecture faible n'est jamais admise."""
    from analytics.scoreboard_clock import TOLERANCE_S, usable_readings

    sure = usable_readings(observations)
    if len(sure) >= 2:
        return sure
    rows = []
    for o in observations:
        try:
            second, period, clock = float(o["second"]), int(o["period"]), int(o["clock_seconds"])
            conf = float(o.get("ocr_confidence") if o.get("ocr_confidence") is not None else 0.0)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if (o.get("is_replay") or o.get("is_break") or not math.isfinite(second) or not math.isfinite(conf)
                or conf < PAIR_MIN_CONFIDENCE or not 1 <= period <= 8 or not 0 <= clock <= 15 * 60 or second < 0):
            continue
        rows.append((second, period, clock, conf))
    rows.sort()
    if len(rows) != 2:
        return sure
    (t1, p1, c1, _), (t2, p2, c2, _) = rows
    dt, dc = t2 - t1, c1 - c2
    stopped = 0 <= dc <= TOLERANCE_S
    running = abs(dc - dt) <= TOLERANCE_S
    if p1 != p2 or dt <= 0 or not (stopped or running):
        return sure
    pair = [(t1, p1, c1), (t2, p2, c2)]
    return pair if _fits_neighbours(pair, sorted(context or [])) else sure


class BoardReader:
    """Relit le bandeau de la vidéo téléversée du match aux instants demandés (secondes de la vidéo du match)."""

    def __init__(self, video_path: Path, rois: list[dict], duration_s: float, team_names=("", ""),
                 max_instants: int = MAX_INSTANTS, max_seconds: float = MAX_SECONDS):
        self.video_path, self.rois, self.duration_s = Path(video_path), list(rois)[:3], float(duration_s or 0)
        self.team_names, self.max_instants = team_names, int(max_instants)
        self.max_seconds = float(max_seconds)
        self.used, self.skipped, self._cap, self._spent = 0, 0, None, 0.0
        self._done: set[float] = set()

    def _open(self):
        if self._cap is None:
            import cv2
            self._cap = cv2.VideoCapture(str(self.video_path))
        return self._cap if self._cap.isOpened() else None

    def close(self):
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def __call__(self, second, context=None) -> list[tuple[float, int, int]]:
        """``context`` : lectures fiables déjà connues [(seconde, période, chrono)], pour juger une paire faible."""
        try:
            s = float(second)
        except (TypeError, ValueError):
            return []
        if not math.isfinite(s) or s < 0 or (self.duration_s and s > self.duration_s + 1):
            return []
        key = round(s * 2) / 2
        if key in self._done:
            return []
        if self.used >= self.max_instants or self._spent >= self.max_seconds:
            self.skipped += 1
            return []
        cap = self._open()
        if cap is None:
            return []
        self._done.add(key)
        self.used += 1
        started = time.monotonic()
        try:
            return self._read(s, cap, context)
        finally:
            self._spent += time.monotonic() - started

    def _read(self, s, cap, context):
        from services.scoreboard_ocr import known_team_names, read_frame_observation
        observations = []
        with known_team_names(*self.team_names):
            for off in OFFSETS_S:
                at = s + off
                if at < 0 or (self.duration_s and at > self.duration_s):
                    continue
                try:
                    obs = read_frame_observation(cap, at, self.rois)
                except Exception:  # noqa: BLE001 - une image illisible ne bloque jamais l'import
                    log.exception("relecture du tableau impossible à %.1f s", at)
                    obs = None
                if obs is not None:
                    observations.append({**obs.to_dict(), "second": round(at, 2)})
        return corroborated(observations, context)


def board_reader_for(db, match, upload_dir) -> BoardReader | None:
    """Lecteur à la demande pour un match à vidéo TÉLÉVERSÉE déjà analysée (zones du bandeau connues), sinon None.

    Jamais pour une capture d'un lien tiers (pixels non conservés) ni une analyse faite sur une ancienne version de la
    vidéo (zones et instants peut-être décalés)."""
    try:
        if getattr(match, "video_source", "") != "upload" or not match.video_path:
            return None
        from services.scoreboard_ocr import match_team_names, ocr_available
        if not ocr_available():
            return None
        from models import VisionAnalysis
        from sqlalchemy import select
        vision = db.scalar(select(VisionAnalysis).where(VisionAnalysis.match_id == match.id)
                           .order_by(VisionAnalysis.id.desc()).limit(1))
        if vision is None or (vision.source_kind or "upload") != "upload":
            return None
        rois = [r for r in json.loads(vision.scoreboard_candidates_json or "[]")
                if isinstance(r, dict) and all(k in r for k in ("x", "y", "w", "h"))]
        if not rois:
            return None
        from services.analysis_product import cached_snapshot
        automatic = cached_snapshot(db, match).get("automatic") or {}
        if automatic.get("stale_source") or not automatic.get("observations"):
            return None
        summary = automatic.get("summary") or {}
        if float(summary.get("source_time_scale") or 1.0) != 1.0 or float(summary.get("source_time_offset_seconds") or 0.0):
            return None
        path = Path(upload_dir) / Path(match.video_path).name
        if not path.is_file():
            return None
        return BoardReader(path, rois, float(vision.duration_seconds or 0), match_team_names(match))
    except Exception:  # noqa: BLE001 - sans lecteur, l'import garde son comportement (lignes rejetées avec raison)
        log.exception("lecteur du tableau à la demande indisponible (match %s)", getattr(match, "id", "?"))
        return None
