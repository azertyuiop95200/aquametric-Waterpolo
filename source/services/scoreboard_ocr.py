"""Scoreboard OCR utilities for owned/local water-polo broadcast video.

Evidence-first: OCR is treated as an observation, never as official truth. The
module can run without Tesseract; callers receive an explicit unavailable state.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterable
import os
import re
import shutil
import logging
from functools import lru_cache
from threading import Lock

from services.broadcast_status import BREAK_RE, FINAL_RE, REPLAY_RE, fold

import cv2
import numpy as np

try:
    import pytesseract
except Exception:  # pragma: no cover - optional at runtime
    pytesseract = None

log = logging.getLogger(__name__)
_onnx_lock = Lock()
_onnx_init_lock = Lock()


@lru_cache(maxsize=1)
def _load_onnx_engine():
    # The wheel includes the models; no video or frame leaves the server.
    try:
        from rapidocr_onnxruntime import RapidOCR
        # The default detector enlarges the SHORT side to 736 pixels. A
        # 640x86 scoreboard then becomes ~5500x736 and exceeds 512 MB during
        # inference. Bound the LONG side instead, keeping normal crops intact.
        return RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1,
                        max_side_len=960, min_side_len=1, det_limit_side_len=960,
                        det_limit_type="max", rec_batch_num=1)
    except Exception:
        log.exception("scoreboard_ocr_backend_unavailable backend=rapidocr")
        return None


def _onnx_engine():
    # lru_cache alone allows concurrent cold misses to construct several models.
    with _onnx_init_lock:
        return _load_onnx_engine()


def ocr_available() -> bool:
    return tesseract_available() or _onnx_engine() is not None


def _bounded_onnx_input(img: np.ndarray) -> np.ndarray:
    height, width = img.shape[:2]
    if max(height, width) > 960:
        scale = 960.0 / max(height, width)
        img = cv2.resize(img, (max(1, round(width * scale)), max(1, round(height * scale))),
                         interpolation=cv2.INTER_AREA)
    # RapidOCR rounds dimensions to multiples of 32. Pad extremely thin crops
    # instead of letting that rounding create a zero-sized model input.
    height, width = img.shape[:2]
    vertical, horizontal = max(0, 32 - height), max(0, 32 - width)
    if vertical or horizontal:
        img = cv2.copyMakeBorder(img, vertical // 2, vertical - vertical // 2,
                                horizontal // 2, horizontal - horizontal // 2,
                                cv2.BORDER_CONSTANT, value=(255, 255, 255))
    return img


def _onnx_image(img: np.ndarray) -> tuple[str, float]:
    if img is None or img.size == 0:
        return "", 0.0
    engine = _onnx_engine()
    if engine is None:
        return "", 0.0
    try:
        with _onnx_lock:
            rows, _ = engine(_bounded_onnx_input(img), use_cls=False)
        if not rows:
            return "", 0.0
        # Preserve the detector's reading order, including spaces between scores.
        return " ".join(str(row[1]) for row in rows), min(float(row[2]) for row in rows)
    except Exception:
        log.exception("scoreboard_ocr_inference_failed backend=rapidocr")
        return "", 0.0


@dataclass
class ScoreboardObservation:
    second: float
    roi_name: str
    raw_text: str
    normalized_text: str
    ocr_confidence: float
    period: int | None
    clock_seconds: int | None
    numbers: list[int]
    home_score: int | None = None
    away_score: int | None = None
    is_replay: bool = False
    is_break: bool = False
    is_final: bool = False

    def to_dict(self):
        return asdict(self)


def _ocr_timeout_seconds() -> float:
    try:
        return max(0.8, min(8.0, float(os.getenv("AQUAMETRIC_OCR_CALL_TIMEOUT", "2.5"))))
    except (TypeError, ValueError):
        return 2.5


def tesseract_available() -> bool:
    if pytesseract is None:
        return False
    configured = os.getenv("TESSERACT_CMD", "").strip()
    if configured:
        pytesseract.pytesseract.tesseract_cmd = configured
        return Path(configured).exists()
    return shutil.which("tesseract") is not None


def _roi(frame: np.ndarray, rect: tuple[float, float, float, float]) -> np.ndarray:
    h, w = frame.shape[:2]
    x, y, rw, rh = rect
    x1, y1 = max(0, int(x * w)), max(0, int(y * h))
    x2, y2 = min(w, max(x1 + 1, int((x + rw) * w))), min(h, max(y1 + 1, int((y + rh) * h)))
    return frame[y1:y2, x1:x2]


def _iter_variants(img: np.ndarray):
    """Compute fallback preprocessing only if OCR actually needs it."""
    if img.size == 0:
        return
    scale = 2.0 if img.shape[1] < 900 else 1.35
    enlarged = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    yield enlarged
    gray = cv2.cvtColor(enlarged, cv2.COLOR_BGR2GRAY)
    denoise = cv2.bilateralFilter(gray, 7, 45, 45)
    clahe = cv2.createCLAHE(clipLimit=2.3, tileGridSize=(8, 8)).apply(denoise)
    yield clahe
    otsu = cv2.threshold(clahe, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    yield otsu
    yield cv2.bitwise_not(otsu)


def _variants(img: np.ndarray) -> list[np.ndarray]:
    return list(_iter_variants(img))


def _parse_clock(text: str) -> int | None:
    matches = re.findall(r"(?<!\d)(\d{1,2})\s*[:.]\s*(\d{2})(?!\d)", text)
    best = None
    for mm, ss in matches:
        m, s = int(mm), int(ss)
        if 0 <= m <= 15 and 0 <= s < 60:
            value = m * 60 + s
            if best is None or value <= 8 * 60 + 59:
                best = value
    if best is None:
        # Dernière minute d'une période : beaucoup de bandeaux affichent
        # « 45.3 » (secondes + dixièmes) au lieu de « 0:45 ». Partie entière à
        # deux chiffres exigée pour ne pas confondre avec un score « 7.6 ».
        sub = re.search(r"(?<![\d:.,])(\d{2})[.,](\d)(?![\d.,:])", text)
        if sub and int(sub.group(1)) < 60:
            best = int(sub.group(1))
    return best


def _parse_period(text: str) -> int | None:
    patterns = [
        r"\bQ\s*([1-4])\b", r"\bP\s*([1-4])\b", r"\bPER\s*([1-4])\b",
        r"\b([1-4])\s*(?:Q|ST|ND|RD|TH)\b",
    ]
    upper = text.upper().replace("O", "0")
    for pattern in patterns:
        m = re.search(pattern, upper)
        if m:
            return int(m.group(1))
    return None


def _broadcast_status(text: str) -> tuple[bool, bool, bool]:
    upper = fold(text)
    return bool(REPLAY_RE.search(upper)), bool(BREAK_RE.search(upper)), bool(FINAL_RE.search(upper))


# P1-535 : libellés de période en toutes lettres (« PERIOD 2 », « QUART 2 », « 2E PÉRIODE », « 1ST QUARTER »)
# ramenés à « Q2 » ; sinon le numéro de période était lu comme le score de l'équipe à domicile (« PERIOD 2 3 2 »
# → 2-3). Prolongation (« OT1 », « PROL 2 ») et numéro de bonnet (« #7 ») retirés : jamais un score.
_PERIOD_BEFORE_RE = re.compile(
    r"\b([1-4])\s*(?:ST|ND|RD|TH|EME|ERE|ER|E)?\s+(?:THE\s+)?(?:PERI[O0]DE?|QUART(?:ER)?|QTR|QT)\b"
)
_PERIOD_AFTER_RE = re.compile(r"\b(?:PERI[O0]DE?|QUART(?:ER)?|QTR|QT)\s*([1-4])\b")
# P1-537 : « 2/4 » (période sur 4) et chrono à l'apostrophe « 4'12 » / « 4'12'' » (bandeaux européens) lus comme
# des scores (2-4, 4-12).
_PERIOD_OUT_OF_FOUR_RE = re.compile(r"(?<![\d/])([1-4])\s*/\s*4(?![\d/])")
_APOSTROPHE_CLOCK_RE = re.compile(r"(?<!\d)(\d{1,2})\s*['’′]\s*(\d{2})(?:\s*(?:''|['’′\"”″]))?(?!\d)")
_OVERTIME_RE = re.compile(r"\b(?:[O0]T|PR[O0]L(?:[O0]NGATI[O0]N)?)\s*[1-9]?\b")
_CAP_NUMBER_RE = re.compile(r"#\s*\d{1,2}(?!\d)")


def _normalize_labels(text: str) -> str:
    out = fold(text)
    out = _APOSTROPHE_CLOCK_RE.sub(lambda m: f" {m.group(1)}:{m.group(2)} ", out)
    out = _PERIOD_OUT_OF_FOUR_RE.sub(lambda m: f" Q{m.group(1)} ", out)
    out = _PERIOD_BEFORE_RE.sub(lambda m: f" Q{m.group(1)} ", out)
    out = _PERIOD_AFTER_RE.sub(lambda m: f" Q{m.group(1)} ", out)
    out = _OVERTIME_RE.sub(" ", out)
    out = _CAP_NUMBER_RE.sub(" ", out)
    return " ".join(out.split())


def _canonical_numeric_tokens(text: str) -> str:
    out = []
    for token in (text or "").split():
        if re.fullmatch(r"[0-9Oo]{1,2}", token):
            token = token.upper().replace("O", "0")
        out.append(token)
    return " ".join(out)


def _extract_numbers(text: str) -> list[int]:
    cleaned = _canonical_numeric_tokens(text)
    # Chrono « m:ss » éventuellement suivi des dixièmes (« 0:45.3 »), puis
    # chrono de dernière minute « 45.3 » : jamais lus comme des scores.
    cleaned = re.sub(r"\d{1,2}\s*[:.]\s*\d{2}(?:[.,]\d)?", " ", cleaned)
    cleaned = re.sub(r"(?<![\d:.,])\d{2}[.,]\d(?![\d.,:])", " ", cleaned)
    cleaned = re.sub(r"\b(?:Q|P|PER)\s*[1-4]\b", " ", cleaned, flags=re.I)
    cleaned = re.sub(r"\b[1-4]\s*(?:Q|ST|ND|RD|TH)\b", " ", cleaned, flags=re.I)
    values = []
    for token in re.findall(r"(?<!\d)\d{1,2}(?!\d)", cleaned):
        n = int(token)
        if 0 <= n <= 40:
            values.append(n)
    return values[:8]


# P1-533 : chrono des tirs / de possession (30 s puis 20 s) affiché à côté du score sur la plupart des tableaux
# de water-polo. Étiqueté (« SHOT 23 », « POSS 18 », « SHOT CLOCK 9.4 »), il était lu comme le score de l'équipe à
# domicile (« SHOT 23 Q3 5:12 4 3 » → 23-4) ou comme le chrono de période. Retiré avant toute lecture ; un nombre
# NON étiqueté reste ambigu et n'est pas deviné.
_SHOT_CLOCK_RE = re.compile(
    r"\b(?:SH[O0]T\s*CL[O0]CK|SH[O0]TCL[O0]CK|SH[O0]T|P[O0]SS(?:ESSI[O0]N)?)\s*[:\-]?\s*\d{1,2}(?:[.,]\d)?(?!\d)", re.I
)


def _strip_shot_clock(text: str) -> str:
    return " ".join(_SHOT_CLOCK_RE.sub(" ", text or "").split())


_STATUS_SCORE_RE = re.compile(r"(?<![\d:.'])\d{1,2}\s*[-–—]\s*\d{1,2}(?![\d:.'])")


def parse_scoreboard_text(text: str) -> dict:
    normalized = " ".join((text or "").replace("\n", " ").split())
    canonical = _normalize_labels(_strip_shot_clock(_canonical_numeric_tokens(normalized)))
    period = _parse_period(canonical)
    clock = _parse_clock(canonical)
    numbers = _extract_numbers(canonical)
    replay, break_flag, final = _broadcast_status(normalized)
    home = away = None
    if (period is not None or clock is not None) and len(numbers) >= 2:
        home, away = numbers[0], numbers[1]
    elif (final or break_flag) and not replay and len(numbers) == 2 and _STATUS_SCORE_RE.search(canonical):
        # P1-539 : écran de fin / pause sans période ni chrono (« GRANVILLE 10 - 9 CNM FINAL ») : le score n'était jamais
        # lu, la ligne était jetée et un but à la sirène finale disparaissait. Seulement deux nombres séparés par un
        # tiret ; ces lignes ne créent jamais de but (elles bornent seulement une fenêtre à vérifier).
        home, away = numbers[0], numbers[1]
    return {
        "normalized_text": normalized,
        "period": period,
        "clock_seconds": clock,
        "numbers": numbers,
        "home_score": home,
        "away_score": away,
        "is_replay": replay,
        "is_break": break_flag,
        "is_final": final,
    }


def _ocr_once(variant: np.ndarray, config: str = "--psm 7") -> tuple[str, float]:
    try:
        data = pytesseract.image_to_data(
            variant,
            config=config,
            output_type=pytesseract.Output.DICT,
            timeout=_ocr_timeout_seconds(),
        )
    except Exception:
        return "", 0.0
    parts, confs = [], []
    for txt, conf in zip(data.get("text", []), data.get("conf", [])):
        txt = (txt or "").strip()
        try:
            cf = float(conf)
        except Exception:
            cf = -1
        if txt:
            parts.append(txt)
            if cf >= 0:
                confs.append(cf)
    return " ".join(parts), (float(np.mean(confs) / 100.0) if confs else 0.0)


def ocr_image(img: np.ndarray) -> tuple[str, float]:
    # Small hosted instances can use the bounded in-process backend instead of
    # starting many Tesseract subprocesses for every cropped scoreboard.
    if os.getenv("AQUAMETRIC_OCR_BACKEND", "auto").lower() == "rapidocr" and _onnx_engine() is not None:
        return _onnx_image(img)
    if not tesseract_available():
        return _onnx_image(img)
    variants = iter(_iter_variants(img))
    first = next(variants, None)
    if first is None:
        return "", 0.0
    text, conf = _ocr_once(first, "--psm 7")
    parsed = parse_scoreboard_text(text)
    # P1-532 : deux nombres sans chrono ni période (« GRANVILLE 1 - 0 CNM », ligne du haut d'un tableau sur deux
    # lignes) ne donnent aucun score exploitable (``parse_scoreboard_text`` exige période ou chrono) : on continue.
    if text and (parsed["clock_seconds"] is not None or (parsed["period"] is not None and len(parsed["numbers"]) >= 2)):
        return text, min(1.0, conf)
    best_text, best_conf, best_utility = text, conf, conf
    from itertools import islice
    tried = [first]
    for variant in islice(variants, 2):
        tried.append(variant)
        t, c = _ocr_once(variant, "--psm 7")
        utility = _ocr_utility(t, c)
        if utility > best_utility:
            best_text, best_conf, best_utility = t, c, utility
    # P1-532 : « --psm 7 » ne lit qu'UNE ligne. Un tableau sur deux lignes (noms + score en haut, période + chrono en
    # bas — affichage le plus courant) n'était jamais lu par Tesseract (logiciel local, Tesseract installé) :
    # « 0 lecture du score » sur une vidéo au tableau parfaitement net. Sans chrono lu, on relit en bloc multi-lignes.
    if parse_scoreboard_text(best_text)["clock_seconds"] is None:
        for variant in tried[:2]:
            t, c = _ocr_once(variant, "--psm 6")
            utility = _ocr_utility(t, c)
            if utility > best_utility:
                best_text, best_conf, best_utility = t, c, utility
    return best_text, min(1.0, max(0.0, best_conf))


def _ocr_utility(text: str, conf: float) -> float:
    p = parse_scoreboard_text(text)
    return conf + (0.18 if p["clock_seconds"] is not None else 0) + (0.12 if p["period"] else 0) + (0.08 if len(p["numbers"]) >= 2 else 0)


def sample_scoreboard_observations(
    video_path: Path,
    rois: Iterable[dict],
    duration_seconds: float,
    max_samples: int = 48,
) -> list[ScoreboardObservation]:
    if not ocr_available():
        return []
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened() or duration_seconds <= 0:
        return []
    try:
        candidates = list(rois)[:2]
        if not candidates:
            return []
        n = max(8, min(max_samples, max(8, int(duration_seconds / 12))))
        end = max(0.0, duration_seconds - 0.25)
        times = np.linspace(0.0, end, n)
        observations: list[ScoreboardObservation] = []
        for second in times:
            best = read_frame_observation(cap, float(second), candidates)
            if best:
                observations.append(best)
        return observations
    finally:
        cap.release()


def read_frame_observation(cap, second: float, candidates: list[dict]) -> ScoreboardObservation | None:
    """Lit le bandeau sur l'image à ``second`` (zones candidates de la première passe) ; ``None`` sans lecture utile."""
    cap.set(cv2.CAP_PROP_POS_MSEC, float(second) * 1000.0)
    ok, frame = cap.read()
    if not ok or frame is None:
        return None
    best = None
    for roi_idx, roi_info in enumerate(candidates):
        rect = tuple(float(roi_info[k]) for k in ("x", "y", "w", "h"))
        text, confidence = ocr_image(_roi(frame, rect))
        parsed = parse_scoreboard_text(text)
        useful = parsed["clock_seconds"] is not None or parsed["period"] is not None or (parsed["home_score"] is not None)
        if not useful:
            continue
        obs = ScoreboardObservation(
            second=round(float(second), 2), roi_name=str(roi_info.get("name", "candidate")),
            raw_text=text, normalized_text=parsed["normalized_text"],
            ocr_confidence=round(confidence, 3), period=parsed["period"],
            clock_seconds=parsed["clock_seconds"], numbers=parsed["numbers"],
            home_score=parsed["home_score"], away_score=parsed["away_score"],
            is_replay=bool(parsed["is_replay"]), is_break=bool(parsed["is_break"]), is_final=bool(parsed["is_final"]),
        )
        if best is None or obs.ocr_confidence > best.ocr_confidence:
            best = obs
        if roi_idx == 0 and confidence >= 0.45 and parsed["clock_seconds"] is not None:
            break
    return best
