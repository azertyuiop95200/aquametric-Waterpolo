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
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
import unicodedata
from threading import Lock

from services.broadcast_status import COMPETITION_STAGE_RE, BREAK_RE, REPLAY_RE, UPCOMING_RE, fold, is_final_status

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


def _reading_order_text(rows) -> str:
    """P1-826 : textes d'une image remis dans l'ordre de lecture (ligne par ligne, puis de gauche à droite).

    Le moteur trie les textes par hauteur à 10 pixels près : en 1080p, « ROUEN 2 | Q2 6:33 | 1 NICE » sortait « ROUEN Q2 6:33
    1 NICE 2 », donc un score INVERSÉ (1–2 pour 2–1). Et deux textes qui se chevauchent nettement ont lu deux fois le même
    morceau d'image (« ROUEN » + « 11 » pour « ROUEN 1 » : le montant du N ; « ROUEN 2 » + « 2Q2 6:33 ») : 11–0 fabriqué."""
    boxes = []
    for row in rows:
        try:
            xs, ys = [float(p[0]) for p in row[0]], [float(p[1]) for p in row[0]]
            boxes.append([min(xs), max(xs), min(ys), max(ys), str(row[1])])
        except (TypeError, ValueError, IndexError):  # forme inattendue : ordre du moteur gardé
            return " ".join(str(r[1]) for r in rows)
    lines: list[list] = []
    for box in sorted(boxes, key=lambda b: b[2] + b[3]):
        height, middle = box[3] - box[2], (box[2] + box[3]) / 2
        ref = lines[-1][0] if lines else None
        if ref is not None and abs(middle - (ref[2] + ref[3]) / 2) < 0.5 * min(height, ref[3] - ref[2]):
            lines[-1].append(box)
        else:
            lines.append([box])
    words = []
    for line in lines:
        previous = None
        for box in sorted(line, key=lambda b: b[0]):
            text = box[4]
            if previous is not None and previous[1] - box[0] >= 0.4 * min(box[3] - box[2], previous[3] - previous[2]):
                before = previous[4].rstrip()[-1:]
                if (before.isalpha() and re.match(r"\d{2}(?!\d|\s*[:.])", text)) or (
                        before.isdecimal() and re.match(re.escape(before) + r"(?:Q|\s|$)", text)):
                    text = text[1:].lstrip()
            if text:
                words.append(text)
            previous = box
    return " ".join(words)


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
        return _reading_order_text(rows), min(float(row[2]) for row in rows)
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
    # P1-563 : « Q2 :31 » (zéro des minutes perdu par l'OCR) était lu 2:31 — le numéro de période devenait les minutes.
    # Un chiffre collé à un libellé de période et séparé du « : » par un espace n'est jamais les minutes du chrono.
    matches = [
        (m.group(1), m.group(3))
        for m in re.finditer(r"(?<!\d)(\d{1,2})(\s*)[:.]\s*(\d{2})(?!\d)", text or "")
        if not (m.group(2) and re.search(r"(?:\bQ|\bP|\bPER|\bQT)\s*$", text[:m.start(1)], re.I))
    ]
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
    # P1-543 : « QT 3:22 » / « Q 3:22 » (Q1 mal lu, ou libellé séparé du numéro) : le chiffre des minutes du chrono
    # était pris pour la période (période 3 en pleine Q1). Un chiffre suivi de « :ss » / « .ss » n'est jamais une période.
    patterns = [
        r"\bQ\s*([1-4])\b(?![:.,'’]\d)", r"\bP\s*([1-4])\b(?![:.,'’]\d)", r"\bPER\s*([1-4])\b(?![:.,'’]\d)",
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
    return bool(REPLAY_RE.search(upper)), bool(BREAK_RE.search(upper)), is_final_status(upper)


# P1-535 : libellés de période en toutes lettres (« PERIOD 2 », « QUART 2 », « 2E PÉRIODE », « 1ST QUARTER »)
# ramenés à « Q2 » ; sinon le numéro de période était lu comme le score de l'équipe à domicile (« PERIOD 2 3 2 »
# → 2-3). Prolongation (« OT1 », « PROL 2 ») et numéro de bonnet (« #7 ») retirés : jamais un score.
_PERIOD_BEFORE_RE = re.compile(
    r"\b([1-4])\s*(?:ST|ND|RD|TH|EME|ERE|ER|E)?\s+(?:THE\s+)?(?:PERI[O0]DE?|QUART(?:ER)?|QTR|QT)\b"
)
# P1-570 : mi-temps d'un match joué en deux périodes (« 1ÈRE MI-TEMPS », « 2E MI-TEMPS 3:12 ») : le numéro de la
# mi-temps était lu comme un score (« 2E MI-TEMPS 3:12 CNM 4 3 GWP » → 2–4). Libellé retiré ; période laissée inconnue
# (une mi-temps n'est pas un quart-temps : rien deviné). « LERE » / « IERE » : « 1 » lu « L » / « I » par l'OCR (sonde
# Tesseract réelle).
_HALF_PERIOD_LABEL_RE = re.compile(
    r"(?:\b[12]\s*(?:ERE|RE|ER|EME|NDE|ND|ST|E)|\b[LI|]\s*(?:ERE|RE)|\b(?:PREMIERE|SECONDE|DEUXIEME))"
    r"\s*MI[\s-]*TE[MPS]{0,3}\b"
    # P1-571 : même chose en anglais et en abrégé (« 1ST HALF », « 2NDHALF », « HALF 2 », « H2 », « 2H ») : « 2ND HALF »
    # devenait la période 2 = Q2 (rapport statistique : 2e mi-temps codée en Q2, avant le changement de côté, Q3 / Q4
    # « sans événement ») et « HALF 2 3:12 CNM 4 3 GWP » / « H2 … » fabriquaient 2–4. Numéro suivi de « :ss » (minutes du
    # chrono) jamais retiré.
    r"|\b(?:[12]\s*(?:ST|ND)|FIRST|SECOND)\s*HALF\b"
    r"|\bHALF\s*[12]\b(?!\s*[:.,]\s*\d)|\bH\s?[12]\b(?!\s*[:.,]\s*\d)|\b[12]H\b"
)
_PERIOD_AFTER_RE = re.compile(r"\b(?:PERI[O0]DE?|QUART(?:ER)?|QTR|QT)\s*([1-4])\b(?![:.,'’]\d)")
# P1-572 : bandeaux étrangers (« PERIODO 2 », « 3° PERIODO », « 2º CUARTO », « CUARTO 2 », « VIERTEL 2 », « 2. VIERTEL »,
# « 2. NEGYED », « 2. ČETVRTINA ») : le numéro de la période devenait le score de l'équipe à domicile (2–4 fabriqué) ou la
# période restait inconnue. Quart-temps nommé → « Q2 ». « TEMPO » (quart en water-polo italien, mi-temps au football) et
# un ordinal seul devant le chrono (« 2ÈME 3:12 ») : libellé retiré, période inconnue (rien deviné). Numéro suivi de
# « :ss » (minutes du chrono) jamais pris.
_FOREIGN_QUARTER = r"(?:PERI[O0]D[O0]|CUARTO|VIERTEL|NEGYED|[CČ]ETVRTINA)"
_FOREIGN_QUARTER_AFTER_RE = re.compile(r"\b" + _FOREIGN_QUARTER + r"\s*([1-4])\b(?![:.,'’]\d)")
_FOREIGN_QUARTER_BEFORE_RE = re.compile(
    r"(?<![\d.,:])([1-4])\s*(?:[º°.]|ST|ND|RD|TH|EME|ERE|ER|E|O|A)?\s*" + _FOREIGN_QUARTER + r"\b")
# P1-575 (a) : « CNM 4 GWP 3 TEMPO 2 3:12 » (bandeau en deux lignes, libellé après les scores) : le score « 3 » de
# l'équipe à l'extérieur était pris pour l'ordinal de « 3 TEMPO » et retiré (faux 4–2). L'ordinal devant TEMPO n'est
# plus retiré quand TEMPO a son propre numéro (non suivi de « :ss »).
_UNKNOWN_PERIOD_LABEL_RE = re.compile(
    r"(?<![\d.,:])[1-4]\s*(?:[º°.]|O|A)?\s*TEMPO\b(?!\s*[1-4]\b(?!\s*[:.,]\s*\d))|\bTEMPO\s*[1-4]\b(?![:.,'’]\d)"
    r"|(?<![\d.,:])\b[1-4]\s*(?:EME|ERE|ER|E)\b(?=\s*\d{1,2}\s*[:.]\s*\d{2}(?!\d))"
)
# P1-537 : « 2/4 » (période sur 4) et chrono à l'apostrophe « 4'12 » / « 4'12'' » (bandeaux européens) lus comme
# des scores (2-4, 4-12).
_PERIOD_OUT_OF_FOUR_RE = re.compile(r"(?<![\d/])([1-4])\s*/\s*4(?![\d/])")
_APOSTROPHE_CLOCK_RE = re.compile(r"(?<!\d)(\d{1,2})\s*['’′]\s*(\d{2})(?:\s*(?:''|['’′\"”″]))?(?!\d)")
# P1-562 : libellés de prolongation encore lus comme score / période ou mangeant le chrono : « ET1 2:00 CNM 10 9 GWP »,
# « OVERTIME 1 … », « EXTRA TIME 1 … » → faux 1–10 ; « 2OT » → 2–10 ; « P5 » / « PER 5 » / « Q5 » → 5–10 ; « 1ST OT » →
# période 1 + faux 0–10 ; « OT 2:00 », « PROL 2:00 », « PROLONGATION 2:00 » : le « 2 » du chrono pris pour le numéro de
# prolongation → chrono et score perdus. Le libellé (ordinal ou chiffre collé devant, numéro après) est retiré, jamais
# le chiffre des minutes du chrono (numéro suivi de « : » / « . » refusé). Période inconnue en prolongation : rien deviné.
_OT_NUMBER = r"(?:\s*[1-9](?!\d|\s*[:.,]\s*\d))?"
_OVERTIME_RE = re.compile(
    r"(?<![A-Z0-9])(?:[1-9](?=[O0]T\b)|[1-9]\s*(?:ST|ND|RD|TH|EME|ERE|ER|E)\s*(?=[O0]T\b|OVER|EXTRA|PR[O0]L))?"
    r"(?:[O0]T|OVER\s*-?\s*TIME(?:\s+PERI[O0]DE?)?|EXTRA\s*-?\s*TIME|PR[O0]L(?:[O0]NGATI[O0]NS?)?\.?)" + _OT_NUMBER
    + r"(?![A-Z0-9])"
    r"|(?<![A-Z0-9])ET\s*[1-9](?!\d|\s*[:.,]\s*\d)(?![A-Z0-9])"
    r"|(?<![A-Z0-9])(?:Q|P|PER)\s*[5-9](?![\dA-Z]|\s*[:.,]\s*\d)"
)
_CAP_NUMBER_RE = re.compile(r"#\s*\d{1,2}(?!\d)")
# P1-547 : période collée au chrono par l'OCR (« Q15:40 » pour « Q1 5:40 ») : lu « chrono 15:40, période inconnue »
# (une période de water-polo dure au plus 8 min). Un seul chiffre de minutes après le chiffre de période.
_GLUED_PERIOD_CLOCK_RE = re.compile(r"\b(Q|P|PER)([1-4])([0-9])\s*([:.])\s*([0-5]\d)(?!\d)", re.I)
# P1-545 : catégorie d'âge collée au « U » dans le nom d'équipe (« FRA U18 2 - 1 ESP U18 ») : jamais un score.
# « U 18 » (séparé) reste ambigu : on ne devine pas.
_AGE_CATEGORY_RE = re.compile(r"\bU(?:[89]|1\d|2[0-3])\b", re.I)
# P2-544 (a) : « Q1 » mal lu juste devant un chrono m:ss (« A1 5:37 », « “A1 5:37 », « QI 5:40 »). Jamais après
# « SERIE » (« SERIE A1 », nom de championnat).
_REAL_PERIOD_LABEL_RE = re.compile(r"\b(?:Q|P|PER)\s*[1-4]\b|\b[1-4]\s*(?:ST|ND|RD|TH)\b")
_MISREAD_Q1_RE = re.compile(
    r"(?<![A-Z0-9])(?<!SERIE )[^\sA-Z0-9:.]?(?:A|@|Q[O0]?|[O0])[1IL|](?=\s+\d{1,2}\s*[:.]\s*\d{2}(?!\d))"
)
# P2-1280 : même confusion pour Q2 à Q4 (Q lu « 0 » / « O » : « GRA 3 - 1 LIL 02 2:09 », sonde H.264 police à chasse
# fixe) : période laissée inconnue et le « 2 » comptait comme un nombre. Seuls les préfixes 0 / O / Q0 / QO (pas A / @).
# P2-1310 : « Q » lu « Y » (« 3-1 Y2 5:09 », sonde bandeau à écusson P2-1305, police à chasse fixe) : même lecture,
# seulement juste devant le chrono et sans vrai libellé de période ailleurs (comme 0 / O).
_MISREAD_QN_RE = re.compile(
    r"(?<![A-Z0-9])(?<!SERIE )[^\sA-Z0-9:.]?(?:Q[O0]?|[O0Y])([2-4])(?=\s+[^\w\s]?\d{1,2}\s*[:.]\s*\d{2}(?!\d))"
)
# P1-1350 : même confusion, COLLÉE au chrono par RapidOCR qui supprime les espaces (« GRA3-1LIL025:20 » pour « GRA 3 - 1
# LIL Q2 5:20 », bandeau à petites lettres 360p, forte compression) : « 025:20 » n'était lu ni comme chrono ni comme
# période, et l'image entière était perdue. Seulement le chiffre 0 (ou Q0 / QO) collé à un chrono à UNE minute (0 à 8),
# jamais derrière un chiffre, et seulement si un score à tiret ou à deux-points est lu ailleurs (le 0 n'est alors jamais
# un score perdu) ; un seul cas dans la lecture, sans vrai libellé de période.
_GLUED_MISREAD_QN_RE = re.compile(r"(?<![0-9:.])(?:Q[O0]|0)([2-4])([0-8])\s*([:.])\s*([0-5]\d)(?!\d)")
# P1-1355 : chrono à TROIS chiffres de minutes (« GRA2:1LIL205:53 », bandeau clair « 2Q 5:53 » lu par RapidOCR à 97 %, « Q »
# lu « 0 », espaces supprimés) : impossible (8 à 12 min par période) → l'image entière était perdue. Les deux premiers
# chiffres sont séparés du chrono (ni période ni score affirmés), seulement si un score à tiret ou à deux-points est lu
# ailleurs (« GRA 2 LIL 205:53 » ne devient jamais 2–20).
# P1-1377 : « LIL:205:42 » (deux-points parasite collé au nom, bandeau clair 11 px CRF 44) : un « : » derrière une LETTRE
# n'empêche plus la séparation (derrière un chiffre, si : « 1:205:42 » reste intact).
_IMPOSSIBLE_MINUTES_RE = re.compile(r"(?<![0-9.])(?<!\d:)(\d{2})([0-8])\s*:\s*([0-5]\d)(?!\d)")
_CLOCK_RE_FOR_PAIR = re.compile(r"(?<!\d)\d{1,2}\s*[:.]\s*[0-5]\d(?!\d)")
# P1-1375 : le tiret d'un bandeau à petites lettres est souvent lu « · » / « • » par RapidOCR (« GRA 2·1LIL025:47 ») :
# compté comme séparateur de score (jamais le point simple : « 2.1 » peut être un chrono à dixièmes) ; un point collé
# derrière le second chiffre (« 1.LIL ») n'empêche plus la paire, un point suivi d'un chiffre (« 1.5 ») si.
_DASH_OR_COLON_PAIR_RE = re.compile(r"(?<!\d)\d{1,2}\s*[-–—:·•]\s*\d{1,2}(?![\d:]|\.\d)")


def _has_score_pair(text: str) -> bool:
    """P1-1377 : paire à tiret / deux-points / point médian dont les deux nombres sont un score possible (≤ 30) :
    « GR42:1LIL205:00 » (« A » lu « 4 » collé au score) ne justifie plus de séparer « 20 » du chrono (faux 1–20)."""
    for m in _DASH_OR_COLON_PAIR_RE.finditer(text):
        a, b = (int(x) for x in re.findall(r"\d+", m.group(0))[:2])
        if a <= 30 and b <= 30:
            return True
    return False
# P2-549 : score à zéro lu avec la lettre O collée au tiret (« CNM O-—O GWP », « O-O ») : le 0–0 initial n'était
# jamais lu, si bien que le premier but du match (0–0 → 1–0) n'avait aucune lecture « avant » et disparaissait.
_SCORE_PAIR_TOKEN_RE = re.compile(r"[0-9Oo]{1,2}(?:[-–—]+[0-9Oo]{1,2})+")
# P1-552 : score collé aux DEUX noms d'équipe avec la lettre O pour zéro (« CNMO-OGWP », « CNMO-1GWP », « CNM1-OGWP »,
# sonde réelle bandeau en bas encadré) : le O n'était pas un chiffre → 0–0 jamais lu, et « CNMO-1GWP SC 17 » donnait
# un faux 1–17 (chrono de possession pris pour le score). Séparé en « CNM 0-1 GWP » (noms d'au moins 2 lettres des
# deux côtés et tiret obligatoires ; un seul côté collé ou pas de tiret : inchangé, rien deviné).
_GLUED_TEAM_PAIR_RE = re.compile(r"([A-Za-z]{2,})([0-9Oo]{1,2})([-–—]+)([0-9Oo]{1,2})([A-Za-z]{2,})")


# P1-551 : vrai libellé « Q1 » précédé d'un ou deux caractères parasites collés, juste devant le chrono (« JQ1 7:33 »,
# « §Q1 7:37 ») : le « 1 » devenait un nombre du score (faux 1–21). Ramené à « Q1 ».
_JUNK_PREFIXED_PERIOD_RE = re.compile(r"(?<!\S)[^\s\d:.]{1,2}(Q[1-4])(?=\s+\d{1,2}\s*[:.]\s*\d{2}(?!\d))")


# P1-553 : score d'un nom d'équipe suivi d'un libellé de période SANS numéro juste devant le chrono (« CNM 3 Qt 5:31 »,
# « CNM 3 Q 5:31 » : « Q1 » dont le 1 est mal lu ou perdu, bandeau en deux lignes lu d'un bloc) : le score 3 devenait la
# période 3 (fausse période 3 d'une lecture dans la frise des périodes, en pleine Q1). Le libellé orphelin est retiré :
# période inconnue, rien deviné. « 3RD QTR », « 3Q », « Q3 », « PERIOD 3 » inchangés.
_ORPHAN_PERIOD_LABEL_RE = re.compile(r"(?<=[A-Z]{2} )(\d{1,2})\s+QT?(?=\s*\d{1,2}\s*[:.]\s*\d{2}(?!\d))")


# P1-573 (a) : ordinal « º » / « ° » lu « O » / « 0 » COLLÉ au numéro (« 4O CUARTO », « 3O PERIODO », « 20 TEMPO ») :
# « 4O » devenait le nombre 40 (faux 40–4). Ramené à « 4º » quand le libellé de période suit, sans numéro après lui.
_GLUED_ORDINAL_ZERO_RE = re.compile(
    r"(?<![\w.,:])([1-4])[O0]\s*(?=(?:PERI[O0]D[O0]|CUARTO|TEMPO|PERI[O0]DE?|QUART(?:ER)?)\b(?!\s*[1-4]\b(?!\s*[:.,]\s*\d)))", re.I)
# P1-573 (b) : libellé de période dans une langue NON reconnue (cyrillique / grec lu en lettres latines par l'OCR,
# « NEPMOA 2 », « NEPIOAOE 2 » ; « SET 2 », « PART 2 », « KWARTA 2 », « 2E KWART », « 2-Я ЧЕТВЕРТЬ »…) juste devant le
# chrono, puis le bandeau classique « ÉQUIPE a b ÉQUIPE » : le numéro de la période devenait le score à domicile (2–4
# fabriqué). Le numéro est retiré seulement si : c'est le SEUL nombre avant le chrono, un mot d'au moins 3 lettres
# l'accompagne, et après le chrono vient exactement « NOM a b NOM » ou « NOM a-b » (rien d'autre de numérique).
# « CNM 4 3:12 3 GWP » (score de part et d'autre du chrono) et « CNM 3 3:12 GWP 2 12 » (chrono de possession non
# étiqueté) restent inchangés. Période laissée inconnue : rien deviné.
_LEADING_CLOCK_RE = re.compile(r"(?<![\d:.,])\d{1,2}\s*[:.]\s*\d{2}(?![\d])")
_UNKNOWN_LABEL_DIGIT_RE = re.compile(r"[1-4](?:[º°.]|-?[^\W\d_]{1,3})?")
_SCOREBOARD_TAIL_RE = re.compile(
    r"(?:[^\W\d_]+\s+)*[^\W\d_]{2,}\s+(?:\d{1,2}\s+\d{1,2}(?:\s+[^\W\d_]+)*\s+[^\W\d_]{2,}"
    r"|\d{1,2}\s*[-–—]+\s*\d{1,2}(?:\s+[^\W\d_]+)*)"
)


def _strip_unknown_period_number(canonical: str) -> str:
    clock = _LEADING_CLOCK_RE.search(canonical)
    if not clock:
        return canonical
    head, tail = canonical[:clock.start()].split(), canonical[clock.end():].strip()
    # Sonde Tesseract réelle : « ΠΕΡΙΟΔΟΣ 2 » lu « NEPIOAO2 2 » (Σ final lu « 2 », collé au mot) → faux 2–2. Un chiffre
    # collé à la fin d'un mot d'au moins 4 lettres est du bruit de lecture, jamais un score : retiré avec le libellé.
    glued = [t for t in head if re.fullmatch(r"[^\W\d_]{4,}\d", t)]
    numeric = [t for t in head if re.search(r"\d", t) and t not in glued]
    if len(numeric) != 1 or not _UNKNOWN_LABEL_DIGIT_RE.fullmatch(numeric[0]):
        return canonical
    if not any(re.fullmatch(r"[^\W\d_]{3,}", t) or t in glued for t in head):
        return canonical
    if not _SCOREBOARD_TAIL_RE.fullmatch(tail):
        return canonical
    head.remove(numeric[0])
    head = [t[:-1] if t in glued else t for t in head]
    return " ".join(head + [canonical[clock.start():clock.end()], tail])


# P1-575 (b) : bandeau en DEUX LIGNES lu panneau par panneau (`_layout_line_read`) : libellé de période non reconnu
# + numéro, puis les équipes empilées « NOM a » / « NOM b » : « KWARTA 2 3:12 CNM 4 GWP 3 », « 3:12 PART 2 CNM 4 GWP 3 »,
# « NEPUOG 2 CNM 4 GWP 3 3:12 » → le numéro de la période devenait le score à domicile (2–4 fabriqué à chaque lecture).
# Le numéro (1–4) est retiré seulement si, chrono mis à part (un seul chrono), la lecture est exactement
# « LIBELLÉ(S) n NOM a NOM b » : un seul nombre dans le libellé, un mot d'au moins 4 lettres (ou « SET ») qui n'est pas
# un des deux noms, les deux noms d'au moins 2 lettres et pas des libellés de statistique (« SHOTS 3 », « EXCL 2 »…).
# Garde-fou volontaire : un nom d'équipe de 3 lettres devant (« CNM 2 3:12 GWP 4 TOL 3 ») ne déclenche rien. Période
# laissée inconnue : rien deviné.
_STAT_LABEL_RE = re.compile(
    r"(?:SHOTS?|TIRS?|EXCL\w*|FOULS?|FAUTES?|TO|TOL|T\.?O\.?|TIME\W?OUTS?|TM|PEN\w*|SC|POSS\w*|EXC|EX|PF|TF)")


def _strip_label_before_stacked_teams(canonical: str) -> str:
    clocks = list(_LEADING_CLOCK_RE.finditer(canonical))
    if len(clocks) != 1:
        return canonical
    clock = clocks[0]
    marker = "\x00"
    tokens = (canonical[:clock.start()] + f" {marker} " + canonical[clock.end():]).split()
    seq = [t for t in tokens if t != marker]
    if len(seq) < 6:
        return canonical
    head, tail = seq[:-4], seq[-4:]
    if not (re.fullmatch(r"[^\W\d_]{2,}", tail[0]) and re.fullmatch(r"\d{1,2}", tail[1])
            and re.fullmatch(r"[^\W\d_]{2,}", tail[2]) and re.fullmatch(r"\d{1,2}", tail[3])):
        return canonical
    if any(_STAT_LABEL_RE.fullmatch(name) for name in (tail[0], tail[2])) or tail[0] == tail[2]:
        return canonical
    numeric = [t for t in head if re.search(r"\d", t)]
    words = [t for t in head if t not in numeric]
    if len(numeric) != 1 or not _UNKNOWN_LABEL_DIGIT_RE.fullmatch(numeric[0]):
        return canonical
    if not all(re.fullmatch(r"[^\W\d_]+", w) for w in words) or any(w in (tail[0], tail[2]) for w in words):
        return canonical
    if not any(len(w) >= 4 or w == "SET" for w in words):
        return canonical
    tokens.remove(numeric[0])
    return " ".join(canonical[clock.start():clock.end()] if t == marker else t for t in tokens)


# P1-576 : grille 2×2 lue ligne par ligne avec le libellé de période intercalé entre les deux équipes
# (« 3:12 CNM 4 PART 2 GWP 3 », « CNM 4 KWARTA 2 GWP 3 3:12 ») : le numéro de la période devenait le score à l'extérieur
# (4–2 fabriqué). Sans connaître les équipes, « PART » ne se distingue pas d'un nom d'équipe : rien n'est deviné. Avec
# les noms du match (``known_team_names``, posé par les analyses vidéo), le numéro est retiré seulement si : chaque
# équipe est reconnue par EXACTEMENT un mot suivi d'un nombre, il reste un SEUL autre nombre (1–4), précédé d'un mot
# qui n'est ni une équipe ni un libellé de statistique (≥ 3 lettres ou « SET »). Période laissée inconnue.
_KNOWN_TEAMS: ContextVar[tuple[frozenset, frozenset] | None] = ContextVar("scoreboard_known_teams", default=None)
_KNOWN_PREFIXES: ContextVar[tuple[frozenset, frozenset] | None] = ContextVar("scoreboard_known_prefixes", default=None)
_TEAM_STOPWORDS = frozenset({"DE", "DES", "DU", "D", "LA", "LE", "LES", "L", "ET", "AND", "THE", "OF", "&"})
_TEAM_GENERIC = frozenset({"WATER", "POLO", "WATERPOLO", "CLUB", "NATATION", "ASSOCIATION", "SPORT", "SPORTS",
                           "SPORTIF", "SPORTIVE", "TEAM", "EQUIPE", "VILLE", "CERCLE", "NAGEURS", "OLYMPIQUE"})


def _ascii_fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in decomposed if not unicodedata.combining(c)).upper()


def _team_aliases(name: str) -> frozenset:
    words = re.findall(r"[A-Z]+", _ascii_fold(name))
    significant = [w for w in words if w not in _TEAM_STOPWORDS]
    aliases = {w for w in significant if len(w) >= 2 and w not in _TEAM_GENERIC}
    if len(significant) >= 2:
        aliases.add("".join(w[0] for w in significant))
    if len(words) >= 2:
        aliases.add("".join(w[0] for w in words))
    if len(significant) >= 2 and any(len(w) <= 3 for w in significant):
        # P2-577 : sigle déjà abrégé dans le nom (« CN Marseille » → « CNM », « SO Rouen » → « SOR »).
        aliases.add("".join(w if len(w) <= 3 else w[0] for w in significant))
    # Un alias qui ressemble à un libellé de statistique (« SC », « TO ») n'identifie jamais une équipe.
    return frozenset(a for a in aliases if len(a) >= 2 and not _STAT_LABEL_RE.fullmatch(a))


def _side_aliases(names) -> frozenset:
    if names is None or isinstance(names, str):
        names = [names or ""]
    aliases: set = set()
    for name in names:
        aliases |= _team_aliases(str(name or ""))
    return frozenset(aliases)


# P1-1341 : sigle de diffusion à 3 lettres = début du nom (« GRA » pour Granville, « LIL » pour Lille, « MAR » pour Cercle
# des Nageurs de Marseille). Seulement pour lire le bandeau (jamais pour comparer deux noms entre eux : « Granville » et
# « Grasse » ne sont pas la même équipe) ; un sigle commun aux deux équipes, ou qui est un mot de bandeau courant
# (« PER », « FIN », « SET »…), n'est jamais pris.
_BROADCAST_PREFIX_STOP = frozenset({
    "PER", "FIN", "MIN", "SEC", "SET", "TOT", "QUA", "DEM", "END", "HAL", "OVE", "TIM", "SHO", "GOA", "BUT", "SCO",
    "LIV", "REP", "PAU", "NEX", "MAT", "PRO", "ATT", "DEF", "HOM", "AWA", "VIS", "LOC", "EXT", "DOM", "TIR", "FAU",
    "EXC", "POS", "PEN", "FOU", "RES", "TEM", "JEU", "PAR", "COU", "SER", "GAM", "PLA", "NAT", "WAT", "POL", "CLU",
})


def _prefix_aliases(names) -> frozenset:
    if names is None or isinstance(names, str):
        names = [names or ""]
    out: set = set()
    for name in names:
        for w in re.findall(r"[A-Z]+", _ascii_fold(str(name or ""))):
            if len(w) >= 4 and w not in _TEAM_STOPWORDS and w not in _TEAM_GENERIC:
                prefix = w[:3]
                if prefix not in _BROADCAST_PREFIX_STOP and not _STAT_LABEL_RE.fullmatch(prefix):
                    out.add(prefix)
    return frozenset(out)


def broadcast_side_aliases(home, away) -> tuple[frozenset, frozenset]:
    """Alias des deux équipes pour lire un bandeau : ceux de ``_side_aliases`` + sigles à 3 lettres (P1-1341) qui ne
    sont pas aussi un alias, ou un sigle, de l'autre équipe."""
    home_full, away_full = _side_aliases(home), _side_aliases(away)
    home_pre, away_pre = _prefix_aliases(home), _prefix_aliases(away)
    home_pre = frozenset(p for p in home_pre if p not in away_pre and p not in away_full)
    away_pre = frozenset(p for p in away_pre if p not in _prefix_aliases(home) and p not in home_full)
    return home_full | home_pre, away_full | away_pre


def match_team_names(match) -> tuple[list[str], list[str]]:
    """Noms connus des deux équipes d'un ``Match`` : (équipe suivie + son club, adversaire). Ordre sans importance."""
    team = getattr(match, "team", None)
    club = getattr(team, "club", None) if team is not None else None
    own = [n for n in (getattr(team, "name", ""), getattr(club, "name", "")) if (n or "").strip()]
    opponent = [n for n in (getattr(match, "opponent", ""),) if (n or "").strip()]
    return own, opponent


@contextmanager
def known_team_names(home, away):
    """Noms des équipes du match (texte ou liste de textes par équipe) pour lever les ambiguïtés de lecture du tableau
    (P1-576). L'ordre des deux équipes n'a pas d'importance : le score reste lu dans l'ordre du bandeau."""
    home_aliases, away_aliases = _side_aliases(home), _side_aliases(away)
    usable = bool(home_aliases) and bool(away_aliases) and not (home_aliases & away_aliases)
    token = _KNOWN_TEAMS.set((home_aliases, away_aliases) if usable else None)
    # P1-1341 : sigles à 3 lettres gardés à part : ils servent à trouver la paire qui suit les noms, jamais à décoller
    # un score d'un nom (« NICO » pour « Nicosie » n'est pas « NIC » + 0).
    home_broadcast, away_broadcast = broadcast_side_aliases(home, away)
    prefix_token = _KNOWN_PREFIXES.set((home_broadcast, away_broadcast) if usable else None)
    try:
        yield
    finally:
        _KNOWN_PREFIXES.reset(prefix_token)
        _KNOWN_TEAMS.reset(token)


def _pair_teams() -> tuple[frozenset, frozenset] | None:
    """Alias pour repérer la paire qui suit les noms du match : noms connus + sigles de diffusion (P1-1341)."""
    return _KNOWN_PREFIXES.get() or _KNOWN_TEAMS.get()


def _matches_team(token: str, aliases: frozenset) -> bool:
    word = _ascii_fold(token)
    if not re.fullmatch(r"[A-Z]{2,}", word):
        return False
    return word in aliases or (len(word) >= 4 and any(len(a) > len(word) and a.startswith(word) for a in aliases))


def _strip_label_between_known_teams(canonical: str) -> tuple[str, tuple[int, int] | None]:
    """Retourne (lecture, paire attendue). Paire attendue = nombres suivant les deux noms reconnus, dans l'ordre du
    bandeau : les heuristiques sans noms ne s'appliquent plus et aucun autre score n'est accepté."""
    teams = _pair_teams()
    if teams is None:
        return canonical, None
    home_aliases, away_aliases = teams
    clock_spans = [m.span() for m in _LEADING_CLOCK_RE.finditer(canonical)]
    if len(clock_spans) > 1:
        return canonical, None
    marker = "\x00"
    if clock_spans:
        start, end = clock_spans[0]
        tokens = (canonical[:start] + f" {marker} " + canonical[end:]).split()
    else:
        tokens = canonical.split()

    def team_index(aliases, other):
        hits = [i for i, t in enumerate(tokens) if _matches_team(t, aliases)]
        if len(hits) != 1 or _matches_team(tokens[hits[0]], other):
            return None
        i = hits[0]
        return i if i + 1 < len(tokens) and re.fullmatch(r"\d{1,2}", tokens[i + 1]) else None

    # P2-1280 : score AU CENTRE, entre les deux noms (« GRA 3 - 1 LIL 02 2:09 », « GRA 3 - 1 LIL 28 2:09 ») : le nombre
    # parasite qui suit le second nom (période mal lue, chrono de possession) était pris pour son score → paire attendue
    # 3–2 / 3–28, et le vrai 3–1 refusé alors qu'il était lu sans les noms. Exactement deux nombres (tiret facultatif)
    # entre les deux noms, chacun présent une seule fois : cette paire est le score attendu.
    home_hits = [i for i, t in enumerate(tokens) if _matches_team(t, home_aliases)]
    away_hits = [i for i, t in enumerate(tokens) if _matches_team(t, away_aliases)]
    if (len(home_hits) == 1 and len(away_hits) == 1 and home_hits[0] != away_hits[0]
            and not _matches_team(tokens[home_hits[0]], away_aliases)
            and not _matches_team(tokens[away_hits[0]], home_aliases)):
        lo, hi = sorted((home_hits[0], away_hits[0]))
        middle = tokens[lo + 1:hi]
        # P1-1350 : score écrit avec deux-points (« GRA 2 : 1 LIL 20 5:59 », bandeau clair « 2Q » lu « 20 ») : même règle ;
        # sans elle, la paire attendue devenait 2–20 et le vrai 2–1, lu sans les noms, était refusé.
        digits = [t for t in middle if not re.fullmatch(r"[-–—:]+", t)]
        shape_ok = len(middle) == 2 or (len(middle) == 3 and re.fullmatch(r"[-–—:]+", middle[1]) is not None)
        if shape_ok and len(digits) == 2 and all(re.fullmatch(r"\d{1,2}", t) for t in digits):
            return canonical, (int(digits[0]), int(digits[1]))

    home_i, away_i = team_index(home_aliases, away_aliases), team_index(away_aliases, home_aliases)
    if home_i is None or away_i is None:
        return canonical, None
    score_positions = {home_i + 1, away_i + 1}
    first, second = sorted(score_positions)
    expected = (int(tokens[first]), int(tokens[second]))
    others = [i for i, t in enumerate(tokens) if t != marker and re.search(r"\d", t) and i not in score_positions]
    if len(others) != 1 or others[0] == 0:
        return canonical, expected
    idx = others[0]
    label = tokens[idx - 1]
    if idx - 1 in (home_i, away_i) or not re.fullmatch(r"[^\W\d_]+", label):
        return canonical, expected
    if _STAT_LABEL_RE.fullmatch(label):
        # Statistique intercalée (« CNM 4 TOL 2 GWP 3 ») : jamais un score non plus.
        if not re.fullmatch(r"\d{1,2}", tokens[idx]):
            return canonical, expected
    elif not (_UNKNOWN_LABEL_DIGIT_RE.fullmatch(tokens[idx]) and (len(label) >= 3 or label == "SET")):
        return canonical, expected
    del tokens[idx]
    if clock_spans:
        start, end = clock_spans[0]
        return " ".join(canonical[start:end] if t == marker else t for t in tokens), expected
    return " ".join(tokens), expected


def _period_pair_outside_noise(canonical: str, pair: tuple[int, int]) -> bool:
    """P1-1340 : vrai si la lecture a exactement un nombre propre en plus de la paire des noms connus, placé avant le
    premier nom ou après le score du second (« 7 GRA 3 LIL 1 2nd », « GRA 3 - 1 LIL 7 Q2 »), jamais entre eux
    (« CNM 4 TOL 2 GWP 3 » : statistique intercalée)."""
    teams = _pair_teams()
    if teams is None:
        return False
    home_aliases, away_aliases = teams
    tokens = _LEADING_CLOCK_RE.sub(" ", canonical).split()
    home_hits = [i for i, t in enumerate(tokens) if _matches_team(t, home_aliases)]
    away_hits = [i for i, t in enumerate(tokens) if _matches_team(t, away_aliases)]
    if len(home_hits) != 1 or len(away_hits) != 1:
        return False
    numeric = [i for i, t in enumerate(tokens) if re.fullmatch(r"\d{1,2}", t)]
    if len(numeric) != 3:
        return False
    lo, hi = sorted((home_hits[0], away_hits[0]))
    between = [i for i in numeric if lo < i < hi]
    if len(between) == 2:
        # Score au centre (« GRA 3 - 1 LIL 7 Q2 ») : le nombre en trop est forcément hors des noms.
        inside = between
    elif len(between) == 1 and lo + 1 in between and hi + 1 in numeric:
        # Un score après chaque nom (« 7 GRA 3 LIL 1 2nd ») : le nombre en trop est avant le premier nom ou après
        # le score du second.
        inside = [lo + 1, hi + 1]
    else:
        return False
    return tuple(int(tokens[i]) for i in inside) == tuple(pair)


# P1-574 (b) : sonde Tesseract réelle « ΠΕΡΙΟΔΟΣ 3 CNM 4 3 GWP » lu « NEPIOAO2 3 CNM 4 3 GWP » (Σ final lu « 2 » collé
# au mot) → faux 2–3. Chiffre collé à la fin d'un mot d'au moins 4 lettres, suivi du numéro 1–4 puis d'une paire encadrée
# par deux noms : bruit de lecture, retiré. « GRANVILLE4 3 CNM » (score collé au nom, sans paire derrière) inchangé.
_GLUED_LABEL_NOISE_RE = re.compile(
    r"\b([^\W\d_]{4,})\d(?=\s+[1-4]\s+[^\W\d_]{3,}\s+\d{1,2}\s+\d{1,2}\s+[^\W\d_]{3,})")


def _normalize_labels(text: str) -> str:
    out = fold(text)
    out = _OVERTIME_RE.sub(" ", out)
    out = _HALF_PERIOD_LABEL_RE.sub(" ", out)
    out = _JUNK_PREFIXED_PERIOD_RE.sub(lambda m: f" {m.group(1)} ", out)
    out = _GLUED_PERIOD_CLOCK_RE.sub(lambda m: f" {m.group(1)}{m.group(2)} {m.group(3)}{m.group(4)}{m.group(5)} ", out)
    out = _ORPHAN_PERIOD_LABEL_RE.sub(lambda m: f"{m.group(1)} ", out)
    out = _APOSTROPHE_CLOCK_RE.sub(lambda m: f" {m.group(1)}:{m.group(2)} ", out)
    out = _PERIOD_OUT_OF_FOUR_RE.sub(lambda m: f" Q{m.group(1)} ", out)
    out = _UNKNOWN_PERIOD_LABEL_RE.sub(" ", out)
    out = _FOREIGN_QUARTER_AFTER_RE.sub(lambda m: f" Q{m.group(1)} ", out)
    out = _FOREIGN_QUARTER_BEFORE_RE.sub(lambda m: f" Q{m.group(1)} ", out)
    out = _PERIOD_BEFORE_RE.sub(lambda m: f" Q{m.group(1)} ", out)
    out = _PERIOD_AFTER_RE.sub(lambda m: f" Q{m.group(1)} ", out)
    out = _CAP_NUMBER_RE.sub(" ", out)
    out = _AGE_CATEGORY_RE.sub(" ", out)
    out = _GLUED_LABEL_NOISE_RE.sub(lambda m: m.group(1), out)
    return " ".join(out.split())


def _canonical_numeric_tokens(text: str) -> str:
    out = []
    for token in (text or "").split():
        # P1-551 : « CNM 1. 1 GWP » (point parasite collé au chiffre, hors chrono) : le 1 n'était pas un nombre propre.
        if re.fullmatch(r"[0-9Oo]{1,2}[.,]", token):
            token = token[:-1]
        glued = _GLUED_TEAM_PAIR_RE.fullmatch(token)
        if glued and re.search(r"[Oo]", glued.group(2) + glued.group(4)):
            left, home, dash, away, right = glued.groups()
            teams = _KNOWN_TEAMS.get()
            if teams and away[1:] in ("O", "o") and "O" + _ascii_fold(right) in teams[0] | teams[1]:
                away, right = away[0], away[1] + right  # P1-839 : « RECCO13-2OLYMPIACOS » était lu 13–20
            out.extend([left, f"{home}{dash}{away}".upper().replace("O", "0"), right])
            continue
        # P1-835 : « ROUEN O- O NICE » (tiret collé d'un seul côté) : le O de « O- » n'était pas un 0.
        if re.fullmatch(r"[0-9Oo]{1,2}[-–—]*|[-–—]+[0-9Oo]{1,2}", token) or _SCORE_PAIR_TOKEN_RE.fullmatch(token):
            token = token.upper().replace("O", "0")
        out.append(token)
    return " ".join(out)


def _extract_numbers(text: str) -> list[int]:
    return [n for n, _clean in _extract_number_tokens(text)]


def _score_clean_text(text: str) -> str:
    cleaned = _canonical_numeric_tokens(text)
    # P1-826 : chrono coupé en fin de zone juste après la période (« NICE Q1 7:5 », « Q1 6:0! ») : lu 7–5 / 6–0. Jamais un
    # score, sauf si un chrono entier est lu ailleurs (« 3:2 » est alors un score écrit à l'allemande).
    if not re.search(r"\d\s*:\s*\d{2}(?!\d)", cleaned):
        cleaned = re.sub(r"(\bQ\s*[1-4]\s+)\d{1,2}\s*:\s*\d?\W*$", r"\1", cleaned)
    # Chrono « m:ss » éventuellement suivi des dixièmes (« 0:45.3 »), puis
    # chrono de dernière minute « 45.3 » : jamais lus comme des scores.
    # P1-1350 : un chrono à deux-points lu (« GRA3 LIL2. 02.4:36 », Q2 lu « 02. » collé au chrono, RapidOCR 360p CRF 44) :
    # le chrono à point « 2. 02 » (score 2 suivi d'un point parasite, puis la période mal lue) était retiré le premier comme
    # chrono et « 36 » restait seul → faux 3–36 à 86 %. Un seul chrono de jeu par bandeau : s'il est écrit avec « : »,
    # seuls les chronos à deux-points sont retirés.
    if re.search(r"\d{1,2}\s*:\s*\d{2}(?!\d)", cleaned):
        cleaned = re.sub(r"\d{1,2}\s*:\s*\d{2}(?:[.,]\d)?", " ", cleaned)
    else:
        cleaned = re.sub(r"\d{1,2}\s*[:.]\s*\d{2}(?:[.,]\d)?", " ", cleaned)
    cleaned = re.sub(r"(?<![\d:.,])\d{2}[.,]\d(?![\d.,:])", " ", cleaned)
    cleaned = re.sub(r"\b(?:Q|P|PER)\s*[1-4]\b", " ", cleaned, flags=re.I)
    cleaned = re.sub(r"\b[1-4]\s*(?:Q|ST|ND|RD|TH)\b", " ", cleaned, flags=re.I)
    return cleaned


def _extract_number_tokens(text: str) -> list[tuple[int, bool]]:
    """Nombres candidats au score, avec un drapeau « propre » : chiffres isolés (espaces, tirets ou bords autour).
    « 9! » ou « A1 » ne sont pas propres (bruit OCR probable)."""
    cleaned = _score_clean_text(text)
    values = []
    for m in re.finditer(r"(?<!\d)\d{1,2}(?!\d)", cleaned):
        n = int(m.group(0))
        if 0 <= n <= 40:
            before = cleaned[m.start() - 1] if m.start() > 0 else " "
            after = cleaned[m.end()] if m.end() < len(cleaned) else " "
            clean = before in " -–—" and after in " -–—"
            values.append((n, clean))
    return values[:8]


# P1-533 : chrono des tirs / de possession (30 s puis 20 s) affiché à côté du score sur la plupart des tableaux
# de water-polo. Étiqueté (« SHOT 23 », « POSS 18 », « SHOT CLOCK 9.4 »), il était lu comme le score de l'équipe à
# domicile (« SHOT 23 Q3 5:12 4 3 » → 23-4) ou comme le chrono de période. Retiré avant toute lecture ; un nombre
# NON étiqueté reste ambigu et n'est pas deviné.
_SHOT_CLOCK_RE = re.compile(
    r"\b(?:SH[O0]T\s*CL[O0]CK|SH[O0]TCL[O0]CK|SH[O0]T|P[O0]SS(?:ESSI[O0]N)?)\s*[:\-]?\s*\d{1,2}(?:[.,]\d)?(?!\d)", re.I
)


# P1-553 (b) : bandeau d'exclusion temporaire (« EXCL CNM #7 0:07 », « EXCLUSION GWP 0:15 », « EJECTION #4 :12 ») :
# son décompte de 20 s était lu comme le chrono de la période (lecture « chrono 0:07 » seule retenue quand le vrai
# tableau était illisible ; sur un bandeau unique, le dernier chrono lu — celui de l'exclusion — remplaçait le vrai).
# Libellé, puis au plus trois mots (équipe, « #7 »), puis le décompte « 0:ss » / « :ss » (≤ 29 s) : retirés. Sans « : »
# (« EXCL 15 ») : voir P1-555 ci-dessous.
_EXCLUSION_TIMER_RE = re.compile(
    r"\b(?:EXCL\w*|EJECT\w*|EXPUL\w*|KICK\s*OUT)\b(?:\s+[^\s:.]+){0,3}?\s+(?:0\s*)?[:.]\s*[0-2]\d(?![\d:.])",
    re.I,
)
# P1-555 : décompte d'exclusion SANS « : » (« EXCL 15 CNM 3 2 GWP » → 15-3 fabriqué ; « EJECTION GWP 12 … CNM 5 6 »
# → 12-5). Le nombre qui suit le libellé d'exclusion — directement ou après au plus trois mots qui ne sont NI des
# nombres NI des périodes (équipe, « #7 ») — est un décompte ou un numéro de bonnet, jamais un score : retiré avec le
# libellé (aussi collé : « EXCL15 », lecture Tesseract réelle). Un nombre isolé ensuite n'est pas deviné
# (« EXCL CNM 3 2 GWP » ne donne plus de score : prudence).
_EXCLUSION_COUNT_RE = re.compile(
    r"\b(?:EXCL[A-Z]*|EJECT[A-Z]*|EXPUL[A-Z]*|KICK\s*OUT)(?![A-Z])"
    r"(?:(?:\s+(?!(?:Q|P|PER|OT)\s*\d\b)(?:[A-Z][^\s:.]*|#\s*\d{1,2})){1,3}?\s+|\s*)[0-2]?\d(?![\d:.,])",
    re.I,
)


# P1-556 : compteurs étiquetés affichés près du score — temps morts restants (« TIMEOUT 1 », « TO 2 », « T.O. 1 »,
# « TEMPS MORT 1 »), fautes / exclusions cumulées (« FOULS 4 2 », « FAUTES 4 »), pénalties (« PEN 3 »), marqueur
# « 5M », compteur entre parenthèses (« CNM (2) 3 2 (1) GWP ») : placés AVANT le score, ils étaient lus comme le score
# de l'équipe à domicile (« TIMEOUT 1 CNM 3 2 GWP » → 1–3). Libellé + un ou deux nombres retirés ; rien deviné.
_LABELLED_COUNTER_RE = re.compile(
    r"(?<![A-Z0-9])(?:TIME\s*-?\s*OUTS?|T\.\s*O\.?|TO|TEMPS\s+MORTS?|FOULS?|FAUTES?|PEN(?:ALT(?:Y|IES))?|PENALTIES)"
    r"\s*[:\-]?\s*\d{1,2}(?:\s+\d{1,2})?(?![\d:.,])",
    re.I,
)
_FIVE_METRE_RE = re.compile(r"(?<![A-Z0-9])5\s?M(?![A-Z0-9])", re.I)
_PAREN_COUNTER_RE = re.compile(r"\(\s*\d{1,2}\s*\)")


# P1-557 : décompte de temps mort / revue vidéo (« TIMEOUT CNM 1:00 », « TIME OUT GWP 0:45 », « TEMPS MORT CNM 0:30 »,
# « VAR REVIEW 0:30 ») : lu comme le chrono de la période (« Q2 3:12 CNM 2-1 GWP TIMEOUT 0:52 » → 0:52 au lieu de 3:12 ;
# bandeau seul → faux chrono 1:00). Libellé + au plus trois mots (équipe, jamais une période ni un nombre) + décompte
# ≤ 2:59 retirés. Le vrai chrono reste lu ailleurs dans la même lecture ; sinon aucun chrono (rien deviné).
_TIMEOUT_TIMER_RE = re.compile(
    r"(?<![A-Z0-9])(?:TEAM\s+)?(?:TIME\s*-?\s*OUTS?|TEMPS\s+MORTS?|T\.\s*O\.?|TO|(?:VAR|VIDEO)\s+REVIEW|REVIEW|CHALLENGE)"
    r"(?:\s+(?!(?:Q|P|PER|OT)\s*\d\b)(?:[A-Z][^\s:.]*)){0,3}?\s*[:\-]?\s*(?:[0-2]\s*)?[:.]\s*[0-5]\d(?![\d:.])",
    re.I,
)
# P1-557 (b) : temps morts restants avec le nom d'équipe entre le libellé et le compteur (« TIMEOUT CNM 2 Q2 3:12 CNM 2 1
# GWP » → faux 2–2) : libellé + équipe + UN nombre retirés, seulement si ce nombre n'est pas suivi d'un autre nombre ou
# d'un tiret (« TIMEOUT CNM 2 1 GWP » reste lu comme avant : disposition ambiguë, rien deviné de plus).
_TEAM_TIMEOUT_COUNTER_RE = re.compile(
    r"(?<![A-Z0-9])(?:TIME\s*-?\s*OUTS?(?:\s+LEFT)?|TEMPS\s+MORTS?)\s+[A-Z]{2,}\s*:?\s*\d(?![\d:.,])(?!\s*[-–—]?\s*\d)",
    re.I,
)


# P1-561 (b) : numéro de rencontre / journée / poule affiché sur le bandeau (« MATCH 12 », « GAME 23 », « ROUND 2 »,
# « DAY 3 », « J7 », « JOURNÉE 7 », « LEG 2 », « POOL 2 », « GROUP 4 », « SEMI 1 », « MATCH N°12 ») : lu comme le score de
# l'équipe à domicile (« MATCH 12 Q1 6:00 CNM 1 0 GWP » → 12–1 fabriqué). Libellé + numéro retirés, seulement si le
# numéro n'est suivi ni d'un autre nombre ni d'un tiret (« FIN DU MATCH 9 7 », « DAY 3-2 » : inchangés, rien deviné).
_FIXTURE_LABEL_RE = re.compile(
    r"(?<![A-Z0-9])(?:(?:MATCH(?:DAY)?|GAME|ROUND|RND|DAY|JOURN[EÉ]E|LEG|GROUPE?|POOL|POULE|SPIEL|JORNADA|GIORNATA"
    r"|RONDE|TOUR|(?:SEMI|QUARTER)\s*-?\s*FINALS?|SEMI)\s*(?:#|N\s*[°º]|N[O0R]\.?\s)?\s*|(?:J|MD|SF|QF)(?=\d))"
    r"\d{1,3}(?![\d:.,'’])(?!\s*[-–—]?\s*\d)",
    re.I,
)


# P1-567 : score SECONDAIRE étiqueté affiché à côté du score du match dans les rencontres aller-retour / en séries —
# cumul (« AGG 12-10 », « AGG. 12-10 », « AGGREGATE », « ON AGG », « CUMUL 12-10 », « (AGG 12-10) »), série
# (« SERIES 1-1 », « SÉRIE 1-0 »), match aller (« 1ST LEG 9-8 », « FIRST LEG », « ALLER 9-8 », « MATCH ALLER »,
# « RETOUR »). Avec un score du match SANS tiret (« Q3 4:12 CNM 5 4 GWP AGG 12-10 »), la seule paire « a-b » était prise
# pour le score (règle P2-550) : faux 12–10 ; une série / un match aller FIGÉ (1-1, 9-8) faisait disparaître tous les buts.
# Libellé + paire (avec ou sans tiret, entre parenthèses ou non) retirés ; jamais un nombre lu.
_SECONDARY_SCORE_RE = re.compile(
    r"\(?\s*(?<![A-Z0-9])(?:(?:ON\s+)?AGG(?:REGATE)?\.?|CUMUL(?:E|ES)?|S[EÉ]RIES?"
    r"|(?:1\s*ST|2\s*ND|FIRST|SECOND)\s+LEG|(?:MATCH\s+)?(?:ALLER|RETOUR))"
    r"\s*[:.]?\s*\d{1,2}\s*[-–—:]?\s*\d{1,2}(?![\d:.,])\s*\)?",
    re.I,
)
# P1-567 : paire entre parenthèses SANS libellé (« CNM 5 4 GWP (12-10) ») : retirée seulement si deux autres nombres
# restent pour le score (voir `parse_scoreboard_text`).
_PAREN_PAIR_RE = re.compile(r"\(\s*\d{1,2}\s*[-–—:]\s*\d{1,2}\s*\)")


def _strip_competition_labels(text: str) -> str:
    # P1-561 (a) : phase de compétition (« 1/8 FINAL » → faux 1–8, « 1/4 FINAL » → période 1) : jamais un nombre lu.
    folded = (text or "").upper().replace("É", "E").replace("È", "E")
    if len(folded) == len(text or ""):
        text = COMPETITION_STAGE_RE.sub(" ", folded)
    text = _SECONDARY_SCORE_RE.sub(" ", text or "")
    return _FIXTURE_LABEL_RE.sub(" ", text or "")


def _strip_shot_clock(text: str) -> str:
    text = _strip_competition_labels(text or "")
    text = _TIMEOUT_TIMER_RE.sub(" ", text or "")
    text = _TEAM_TIMEOUT_COUNTER_RE.sub(" ", text)
    text = _EXCLUSION_TIMER_RE.sub(" ", text)
    text = _EXCLUSION_COUNT_RE.sub(" ", text)
    text = _LABELLED_COUNTER_RE.sub(" ", text)
    text = _PAREN_COUNTER_RE.sub(" ", _FIVE_METRE_RE.sub(" ", text))
    return " ".join(_SHOT_CLOCK_RE.sub(" ", text).split())


def _adjacent_pair_after_name(canonical: str) -> tuple[int, int] | None:
    tokens = _score_clean_text(canonical).split()
    idx = [i for i, t in enumerate(tokens) if re.fullmatch(r"\d{1,2}", t)]
    if len(idx) != 3 or any(int(tokens[i]) > 40 for i in idx):
        return None
    i0, i1, i2 = idx
    if i2 != i1 + 1 or i1 - i0 < 2:
        return None
    # Nom d'équipe (≥ 3 lettres) entre le nombre isolé et la paire, et AUCUN avant le nombre isolé : « CNM 3 GWP 2 12 »
    # (chrono de possession après le score) garde la règle historique 3–2.
    if not any(re.fullmatch(r"[A-Z]{3,}", t) for t in tokens[i0 + 1:i1]):
        return None
    # P1-574 : … sauf libellé de période non reconnu + numéro 1–4 devant une paire ENCADRÉE par deux noms (« KWARTA 2
    # CNM 4 3 GWP 3:12 », « NEPUOG 2 CNM 4 3 GWP ») : le numéro devenait le score à domicile (2–4 fabriqué). Un nom
    # d'au moins 3 lettres juste après la paire exigé : « CNM 3 GWP 2 12 » garde la règle historique.
    framed_label = (int(tokens[i0]) <= 4 and i2 + 1 < len(tokens)
                    and re.fullmatch(r"[^\W\d_]{3,}", tokens[i2 + 1]) is not None)
    if (any(re.fullmatch(r"[A-Z]{3,}", t) for t in tokens[:i0]) and not framed_label) or int(tokens[i0]) > 30:
        return None
    # Le nombre isolé doit bien être un mot à part (pas « A1 », « 9! » : extraction propre exigée).
    if len(_extract_number_tokens(canonical)) != 3 or not all(c for _n, c in _extract_number_tokens(canonical)):
        return None
    return int(tokens[i1]), int(tokens[i2])


_STATUS_SCORE_RE = re.compile(r"(?<![\d:.'])\d{1,2}\s*[-–—]\s*\d{1,2}(?![\d:.'])")
# P2-550 : paire « a - b » (tirets multiples tolérés : « 3 —-— 1 ») et paire coupée en fin de lecture (« CNM 1 - »).
_SCORE_DASH_PAIR_RE = re.compile(r"(?<![\d:.'])\d{1,2}\s*[-–—]+\s*\d{1,2}(?![\d:.'])")
_TRUNCATED_PAIR_RE = re.compile(r"(?<![\d:.'])\d{1,2}\s*[-–—]+\s*$")
_UNREAD_ZERO_RE = re.compile(r"(?<![\d:.'])\d{1,2}\s*[-–—]+\s*(?:(@)|Q([@A-Z]{2,}))")


def _unread_zero_pair(text: str) -> bool:
    """P1-858 : « 4 ROUEN 1-Q@NICE Q1 6:22 » : le « 0 » du score est lu « Q », « @ » ou « Q@ » et un parasite placé avant le
    premier nom devenait le score (faux 4–1, puis 7–1). « GWP 1 - QATAR 2 » n'est pas concerné : Q compte seulement s'il est
    suivi de « @ » ou collé au nom d'une des deux équipes du match."""
    teams = _KNOWN_TEAMS.get()
    names = [name for side in teams or () for name in side if len(name) >= 3]
    for found in _UNREAD_ZERO_RE.finditer(_ascii_fold(text).upper()):
        rest = found.group(2) or ""
        if found.group(1) or rest.startswith("@") or any(rest.startswith(name) for name in names if not name.startswith("Q")):
            return True
    return False


# P1-559 (b) : décompte d'un écran d'attente, entier ou coupé en fin de zone (« 1:30 », « 0:2 », « 0: »).
_UPCOMING_COUNTDOWN_RE = re.compile(
    r"(?<![\dA-Z-])(?:\d{1,2}\s*[:.]\s*\d{0,2}|O\s*[:.]\s*\d{1,2})(?![\d-])", re.I
)


# P1-560 : numéro de la période terminée sur un écran de pause (« FIN DU 1ER QUART », « END OF 2ND QUARTER »).
_BREAK_ORDINAL_RE = re.compile(r"(?<![\dA-Z])[1-4]\s*(?:ST|ND|RD|TH|EME|ERE|ER|RE|E)(?=\s+(?:QU|PER|Q\b)|\s*$)", re.I)


# P1-824 : le moteur du site (RapidOCR) supprime souvent les espaces entre deux textes voisins. Sonde réelle (13 bandeaux,
# 2 polices) : « ROUEN1Q14:11 0 NICE » / « ROU1-0NICQ14:11 » étaient lus chrono 14:11 (impossible : 8 min au plus) et
# période inconnue ; « 2eQT6:33 » période inconnue. Libellé « Q » + période + chrono séparé de ce qui le précède ; « 1Q10:00 »
# (1er quart écrit « 1Q », 10 min affichées) n'est pas touché.
_GLUED_BEFORE_PERIOD_RE = re.compile(
    r"(?<=[A-Za-z0-9])(?<!(?<![A-Za-z0-9])[1-4](?=Q10[:.]))Q([1-4])(?:([0-9])\s*([:.])\s*([0-5]\d)(?!\d)"
    r"|(?=\s+\d{1,2}\s*[:.]\s*\d{2}(?!\d)))")
_GLUED_ORDINAL_QUARTER_RE = re.compile(
    r"(?<![A-Za-z0-9.,:])(?:([1-4])\s*(?:ERE|ER|EME|ND|RD|ST|TH|E)|[LI|]\s*(?:ERE|ER|ST))\s*(?:QTR|QT|QUART(?:ER)?)\.?"
    r"(?=\s*\d{1,2}\s*[:.]\s*\d{2}(?!\d))", re.I)


# P1-834 : période au CENTRE du bandeau, collée au score de droite. Sonde réelle (vidéo 1080p, moteur du site) :
# « ROUEN 1 Q2ONICE », « ROUEN 1 Q21 NICE » (affiché « ROUEN 1 Q2 1 NICE ») → ni période ni score : toute la 2e période
# manquait, le rapport l'annonçait « absente de la vidéo ». Une période n'a qu'un chiffre (1 à 4) : ce qui suit est le chrono ou le score.
# Seulement si la ligne ENTIÈRE est « NOM score période [chrono] score NOM » ; « O » collé à un nom : `_unglue_known_zero`
# (« Q2ORLEANS » n'est jamais un 0). « IRAQ2 » : le Q d'un nom n'est pas un libellé (chiffre ou espace exigé devant).
_CENTRE_PERIOD_RE = re.compile(
    r"(?P<team>[^\W\d_][^\d:]*?)\s*(?P<home>\d{1,2})?\s*(?<=[\d\s])(?:QT?|P)(?P<period>[1-4])\s*"
    r"(?P<clock>\d{1,2}\s*:\s*[0-5]\d)?\s*(?P<away>\d{1,2}|\d?[Oo](?=\s))?\s*(?P<other>[^\W\d_][^\d:]*)", re.I)
# Chrono m:ss collé au score de droite (« 6:331 NICE », « 6:33ONICE ») : les secondes n'ont que deux chiffres. « 0:453 » exclu
# (dixièmes de la dernière minute dont le point est perdu).
_CLOCK_GLUED_SCORE_RE = re.compile(
    r"(?<![\d:.,])((?:[1-9]|1\d)\s*:\s*[0-5]\d)(?=(?:\d{1,2}|O)?\s*[^\W\d_]{2,}[^\d:]*$)", re.I)


# P1-835 : période écrite EN TOUTES LETTRES (« PÉRIODE 1 », « QUART-TEMPS 2 », « 1ÈRE PÉRIODE », « 2. VIERTEL ») : le moteur du
# site colle le numéro au chrono (« NICEPERIODE14:11 » pour « NICE PÉRIODE 1 4:11 ») ou le libellé à ses voisins
# (« 1EREPERIODE4:11 »). Lu « chrono 14:11 » (faux : 8 min au plus) ou rien du tout. « 10:00 » reste ambigu : inchangé.
_WORD_PERIOD = r"(?:P[EÉ]RI[O0]D[EO0]?|QUART(?:ER)?|QTR|CUARTO|VIERTEL|NEGYED)"
_QUART_TEMPS_RE = re.compile(r"QUART\s*[-–—.]?\s*TEMPS", re.I)
_GLUED_WORD_CLOCK_RE = re.compile(
    r"(?:" + _WORD_PERIOD + r"|(?<![A-Za-z])(?:QT|PER))\s*(?!10\s*[:.]\s*00)([1-4])\s*(\d)\s*[:.]\s*([0-5]\d)(?!\d)", re.I)
# P1-839 : score collé DEVANT un libellé qui a son propre numéro et son chrono (« DOUAI7QT 3 1:47 », « NICE 3P15:48 »), et
# score nu devant ce libellé (« ROUEN 1 QT 2 4:46 5 NICE » était lu période 1, score 2–5) : le numéro APRÈS le libellé compte.
_SCORE_THEN_PERIOD_RE = re.compile(
    r"(?<![\d:.,])(\d{1,2})\s*(" + _WORD_PERIOD + r"|QT|PER|P)\s*(?!10\s*[:.]\s*00)([1-4])\s*(\d)\s*[:.]\s*([0-5]\d)(?!\d)", re.I)
_CLOCK_THEN_LABEL_RE = re.compile(r"(?<![\d:.,])(\d{1,2}:[0-5]\d)(?=(?:" + _WORD_PERIOD + r"|QT|Q|PER|P)\s*[1-4](?!\d))", re.I)
_TEAM_THEN_ORDINAL_RE = re.compile(
    r"(?<![A-Za-z])([^\W\d_]{3,})(?=[1-4]\s*(?:[ÈEÉ]RE|ER|[ÈEÉ]ME|ND|RD|ST|TH|E|[º°.])\s*(?:" + _WORD_PERIOD + r"|QT)(?![A-Za-z]))", re.I)
_TEAM_THEN_LABEL_RE = re.compile(r"(?<![A-Za-z])([^\W\d_]{3,}?)(QT|PER|P)(?=\s*[1-4]\s*\d?\s*[:.\s]\s*\d)", re.I)
_ORDINAL_JUST_BEFORE_RE = re.compile(r"[1-4]\s*(?:[ÈEÉ]RE|ER|[ÈEÉ]ME|ND|RD|ST|TH|E|[º°.])?\s*$", re.I)
_GLUED_ORDINAL_WORD_RE = re.compile(
    r"(?:(?<![A-Za-z0-9.,:])([1-4])\s*(?:E|[º°.])|(?<![0-9.,:])([1-4])\s*(?:[ÈEÉ]RE|ER|[ÈEÉ]ME|ND|RD|ST|TH))\s*"
    + _WORD_PERIOD + r"(?=\s*\d{1,2}\s*[:.]\s*\d{2}(?!\d)|\s*$)", re.I)


_OVERTIME_WORD_RE = re.compile(r"OVER\s*-?\s*TIME|EXTRA\s*-?\s*TIME|PR[O0]L|(?<![A-Z0-9])[O0]T\d?(?![A-Z0-9])", re.I)


def _unglue_word_period(text: str) -> str:
    if _OVERTIME_WORD_RE.search(text):
        return text  # « OVERTIME PERIOD 1 2:00 » : jamais la période 1
    text = _CLOCK_THEN_LABEL_RE.sub(r"\1 ", _QUART_TEMPS_RE.sub("QUART ", text))
    teams = _KNOWN_TEAMS.get()
    if teams is not None:  # « TOULONPER 13:09 » : le libellé collé au nom d'une équipe du match (jamais à un mot inconnu)
        aliases = teams[0] | teams[1]

        def after_team(m):
            name = _ascii_fold(m[1])
            whole = _ascii_fold(m[1] + m[2])
            return f"{m[1]} {m[2]}" if name in aliases and not any(a.startswith(whole) for a in aliases) else m[0]
        text = _TEAM_THEN_LABEL_RE.sub(after_team, text)
        # « SETE1. VIERTEL », « NICE4E PERIODE » : ordinal de la période collé au nom d'une équipe du match.
        text = _TEAM_THEN_ORDINAL_RE.sub(
            lambda m: f"{m[1]} " if _ascii_fold(m[1]) in aliases else m[0], text)
    text = _SCORE_THEN_PERIOD_RE.sub(lambda m: f"{m[1]} Q{m[3]} {m[4]}:{m[5]} ", text)
    text = _GLUED_ORDINAL_WORD_RE.sub(lambda m: f" Q{m.group(1) or m.group(2)} ", text)

    def split(m):
        before = _ORDINAL_JUST_BEFORE_RE.search(text[:m.start()])
        # « 1ÈRE PÉRIODE 12:00 » : le numéro est déjà donné, ce qui suit est le chrono entier. Un chiffre nu devant
        # (« CNM 4 PÉRIODE 2 3:12 ») est un score.
        if before and not before.group(0).strip().isdigit():
            return m.group(0)
        return f" Q{m.group(1)} {m.group(2)}:{m.group(3)} "
    return _GLUED_WORD_CLOCK_RE.sub(split, text)


def _unglue_centre(text: str) -> str:
    m = _CENTRE_PERIOD_RE.fullmatch(text)
    if m:
        parts = (m["team"], m["home"], f"Q{m['period']}", m["clock"], m["away"], m["other"])
        text = " ".join(part for part in parts if part)
    return _CLOCK_GLUED_SCORE_RE.sub(r"\1 ", text)


# P1-1350 : période ordinale COLLÉE au nom qui précède par RapidOCR (« 3GRAILIL2nd5:25 » pour « 3 GRA 1 LIL 2nd 5:25 »,
# bandeau sans tiret à petites lettres, 360p CRF 44 ; le « 1 » lu « I ») : le « 2 » de « 2nd » était pris pour le score
# de la seconde équipe → faux 3–2 / 2–2 à 80–95 % sur 8 images sur 16. Séparée seulement juste devant un chrono ou en
# fin de lecture, collée à une lettre (jamais à un chiffre : « 12nd » reste tel quel).
_GLUED_ORDINAL_PERIOD_RE = re.compile(
    r"(?<=[A-Za-z])([1-4])(ST|ND|RD|TH)(?![A-Za-z])(?=\s*\d{1,2}\s*[:.]\s*\d{2}(?!\d)|\s*$)", re.I)


# P1-1360 : même ordinal collé, mal lu (« 2GRA2d6:00 », « 2GRATUF2d5:47 », « 2G8AILT2md5:34 » pour « 2 GRA 1 LIL 2nd »,
# zone détectée automatiquement, 11 px, CRF 44) : faux 2–2 à 69–71 %. Chiffre collé à une lettre puis à une ou deux
# minuscules (n, d, m, r) juste devant un chrono : retiré (ni score, ni période affirmée).
_GLUED_MISREAD_ORDINAL_RE = re.compile(r"(?<=[A-Za-z])[1-4](?:n|d|nd|md|rn|m|rd)(?![A-Za-z])(?=\s*\d{1,2}\s*[:.]\s*\d{2}(?!\d))")


def _unglue_period(text: str) -> str:
    text = _GLUED_ORDINAL_PERIOD_RE.sub(lambda m: f" {m.group(1)}{m.group(2)} ", text)
    text = _GLUED_MISREAD_ORDINAL_RE.sub(" ", text)
    text = _unglue_centre(_unglue_word_period(text))
    text = _GLUED_ORDINAL_QUARTER_RE.sub(lambda m: f" Q{m.group(1) or 1} ", text)

    def split(m):
        clock = f" {m.group(2)}:{m.group(4)}" if m.group(2) else ""
        return f" Q{m.group(1)}{clock} "
    return " ".join(_GLUED_BEFORE_PERIOD_RE.sub(split, text).split())


_COLON_ZERO_RE = re.compile(r"([^\W\d_]{3,}?)\s*([Oo]|\d{1,2})\s*:\s*([Oo]|\d{1,2})\s*([^\W\d_]{3,})")


def _unglue_known_zero(text: str) -> str:
    """P1-824 : score 0 lu « O » et collé au nom d'une équipe DU MATCH (« ROUENO Q17:59 ONICE », « ROUO … NICO ») : le 0–0
    initial n'était jamais lu, donc le premier but non plus. Seulement si le reste du mot est le nom connu (ou son début,
    3 lettres au moins) et si le mot entier n'est ni un nom connu ni son début (« NICO » pour « Nicosie » inchangé)."""
    teams = _KNOWN_TEAMS.get()
    if teams is None:
        return text
    aliases = teams[0] | teams[1]

    def known(word):
        return word in aliases or (len(word) >= 3 and any(a.startswith(word) for a in aliases))
    # P1-835 : score à deux-points dont un zéro est lu « O » (« ROUEN O:O NICE », « ROUENO:O NICE », « 1:ONICE ») entre les
    # deux équipes du match : le 0–0 initial n'était jamais lu.
    def colon(m):
        left, right = _ascii_fold(m[1]), _ascii_fold(m[4])
        if "O" not in (m[2] + m[3]).upper() or not (known(left) and known(right)):
            return m[0]
        return f"{m[1]} {m[2]}:{m[3]} {m[4]}".replace(f" {m[2]}:{m[3]} ", f" {m[2]}:{m[3]} ".upper().replace("O", "0"))
    text = _COLON_ZERO_RE.sub(colon, text)
    out = []
    for position, token in enumerate(text.split()):
        word = _ascii_fold(token)
        # P1-837 : nom coupé par le bord gauche de la zone, 0 collé (« OUENO Q1 ONICE ») ; période collée au nom
        # (« ROUEN 5-3 NICEQ3 », bandeau sans chrono).
        if (position == 0 and word.endswith("O") and len(word) >= 5 and not known(word)
                and any(a.endswith(word[:-1]) for a in aliases) and not any(a.endswith(word) for a in aliases)):
            out += [token[:-1], "0"]
            continue
        period = re.fullmatch(r"([A-Z]{3,})(Q[1-4])", word)
        if period and known(period.group(1)) and not known(period.group(1) + "Q"):  # « IRAQ2 » : Q du nom
            out += [period.group(1), period.group(2)]
            continue
        half = re.fullmatch(r"([A-Z]{3,}?)O([-–—]+)", word)
        if half and known(half.group(1)):  # « ROUO- ONIC » : le tiret resté avec l'équipe de gauche
            out += [half.group(1), "0-"]
            continue
        pair = re.fullmatch(r"([A-Z]{3,}?)([O\d]\d?)([-–—]+)([O\d]\d?)", word)
        if pair and known(pair.group(1)):  # « ROUENO-O NICE » : une seule des deux équipes collée au score
            out += [pair.group(1), f"{pair.group(2)}-{pair.group(4)}".replace("O", "0")]
            continue
        after = re.fullmatch(r"([O\d]\d?[-–—]+)O([A-Z]{3,})", word)
        if after and known(after.group(2)) and not known("O" + after.group(2)):  # « ROUEN 1-ONICE »
            out += [after.group(1).replace("O", "0") + "0", after.group(2)]
            continue
        if re.fullmatch(r"[A-Z]{3,}", word) and not known(word):
            if word.endswith("O") and known(word[:-1]):
                out += [token[:-1], "0"]
                continue
            if word.startswith("O") and known(word[1:]):
                out += ["0", token[1:]]
                continue
        out.append(token)
    return " ".join(out)


# P1-880 : mots collés et « O » lu zéro par RapidOCR sur les écrans de statut. Jamais sur un nom d'équipe : « FIN » seul
# est aussi la Finlande, « FINAL 4 » une phase de compétition ; il faut un score « a-b » juste derrière.
_PAIR_AHEAD = r"(?=\s*\d{1,2}\s*[-–—]\s*\d{1,2}(?!\d))"
_STATUS_UNGLUE = (
    (re.compile(r"\bEND\s*[O0]F(?:\s*THE\b)?\s*Q\s*([1-4])", re.I), r"END OF Q\1 "),
    (re.compile(r"\bEND\s+[O0]F\b", re.I), "END OF"),
    (re.compile(r"\bFIN\s*D(U|E)\s*Q\s*([1-4])", re.I), r"FIN D\1 Q\2 "),
    # « Q13-20 » reste illisible : c'est peut-être le chrono 3:20.
    (re.compile(r"(?<![A-Z0-9])Q([1-4])(?=(?:\d{1,2}\s*[-–—]\s*\d|\d{2}\s*[-–—]\s*\d{2})(?!\d))", re.I), r"Q\1 "),
    (re.compile(r"\b(FINAL|HALF\s*TIME|FULL\s*TIME)" + _PAIR_AHEAD, re.I), r"\1 "),
    (re.compile(r"\b(REPLAY|RALENTI)(?=[A-Z0-9])", re.I), r"\1 "),
    (re.compile(r"(?<=\d)(REPLAY|RALENTI)\b", re.I), r" \1"),
)
_ZERO_IN_WORD_RE = re.compile(r"(?<=[^\W\d_])0(?=[^\W\d_])")


def _unglue_status(text: str) -> str:
    for pattern, replacement in _STATUS_UNGLUE:
        text = pattern.sub(replacement, text)
    return " ".join(text.split())


# P2-1265 : Tesseract colle souvent le score au nom de l'équipe et lit le 5 comme un S (« GRA 5 - 4 LIL » → « GRAS — 4
# LIL », « GRA 6 - 5 LIL » → « GRA6—-—S LIL ») : aucun score lu. Avec les noms CONNUS du match seulement : un mot qui
# commence par un nom connu (3 lettres au moins, le mot entier n'étant pas lui-même un nom connu) suivi d'un ou deux
# caractères de chiffre (chiffres, ou S/O/I/Z/B lus à la place de 5/0/1/2/8), éventuellement tiret et second nombre,
# est décollé. Symétrique devant le nom (« 4LIL » / « SLIL »). Rien n'est décollé sans les noms du match.
_DIGIT_LIKE = str.maketrans({"S": "5", "O": "0", "I": "1", "Z": "2", "B": "8"})
_GLUED_AFTER_NAME_RE = re.compile(r"([0-9SOIZB]{1,2})(?:([-–—]+)([0-9SOIZB]{1,2}))?")
_GLUED_BEFORE_NAME_RE = re.compile(r"(?:([0-9SOIZB]{1,2})([-–—]+))?([0-9SOIZB]{1,2})")


def _unglue_known_team_digits(text: str) -> str:
    teams = _KNOWN_TEAMS.get()
    if teams is None:
        return text
    aliases = sorted((a for a in teams[0] | teams[1] if len(a) >= 3), key=len, reverse=True)
    if not aliases:
        return text
    out = []
    for token in (text or "").split():
        word = _ascii_fold(token)
        if word in teams[0] | teams[1] or not re.fullmatch(r"[A-Z0-9\-–—]+", word):
            out.append(token)
            continue
        done = False
        for alias in aliases:
            if word.startswith(alias) and len(word) > len(alias):
                m = _GLUED_AFTER_NAME_RE.fullmatch(word[len(alias):])
                if m:
                    parts = [alias, m.group(1).translate(_DIGIT_LIKE)]
                    if m.group(3):
                        parts += [m.group(2), m.group(3).translate(_DIGIT_LIKE)]
                    out.extend(parts)
                    done = True
                    break
            if word.endswith(alias) and len(word) > len(alias):
                m = _GLUED_BEFORE_NAME_RE.fullmatch(word[:-len(alias)])
                if m:
                    parts = ([m.group(1).translate(_DIGIT_LIKE), m.group(2)] if m.group(1) else []) + [
                        m.group(3).translate(_DIGIT_LIKE), alias]
                    out.extend(parts)
                    done = True
                    break
        if not done:
            out.append(token)
    return " ".join(out)


# P1-1335 : chrono de possession collé au chrono de jeu par le moteur du site, devant « NOM score-score NOM »
# (« Q25:3505GRA3-1LIL » pour « Q2 5:35 05 GRA 3-1 LIL ») : ni période, ni chrono, ni score. Les secondes n'ont que deux
# chiffres : les deux suivants (00 à 30) sont séparés, seulement si un nom suivi d'un score à tiret vient ensuite.
_CLOCK_GLUED_SHOT_RE = re.compile(
    r"(?:(?<=[Qq][1-4])|(?<![\d:.,]))(\d[:.][0-5]\d)([0-2]\d|30)(?=\s?[^\W\d_]{2,}\s*\d{1,2}\s*[-–]\s*\d{1,2}(?!\d))")


# P1-1365 : nom ou sigle connu du match lu avec UN chiffre à la place d'une lettre intérieure (« 2G8AILT2md5:34 » pour
# « 2 GRA 1 LIL 2nd 5:34 », RapidOCR, bandeau à petites lettres 360p CRF 44) : le 8 devenait le score de la seconde
# équipe (faux 2–8 à 75 %). Seulement avec les noms connus (alias ou sigle de diffusion d'au moins 3 lettres), seulement
# un chiffre ENTOURÉ de lettres et placé à l'intérieur du nom (jamais sa première ni sa dernière lettre), toutes les autres
# lettres identiques au nom : le chiffre est rendu à la lettre du nom. Un score collé ENTRE deux noms (« GRA3LIL ») est au
# bord d'un nom et n'est jamais touché.
_DIGIT_INSIDE_WORD_RE = re.compile(r"(?<=[A-Z])\d(?=[A-Z])")


# P1-1378 : chiffres du score lus comme des lettres ENTRE les deux noms connus (« GRA Z- I LIL Q2 6:00 » pour
# « GRA 2 - 1 LIL », Tesseract, bandeau 13 px CRF 44) : aucun score. Rendus en chiffres seulement si, entre les deux
# noms, il n'y a QUE deux caractères isolés séparés par un tiret / deux-points (au moins un des deux est une lettre).
_LETTER_DIGITS = {"Z": "2", "I": "1", "l": "1", "|": "1", "O": "0", "o": "0", "S": "5", "B": "8"}
_LETTER_PAIR_RE = re.compile(r"^\s*([0-9ZIlOoSB|])\s*([-–—:])\s*([0-9ZIlOoSB|])\s*$")


def _letter_pair_between_known_names(text: str) -> str:
    teams = _pair_teams()
    if teams is None or not text:
        return text
    words = list(re.finditer(r"\S+", text))
    for i, first in enumerate(words):
        for side, other in ((teams[0], teams[1]), (teams[1], teams[0])):
            if not _matches_team(first.group(0), side):
                continue
            for j in range(i + 1, min(i + 5, len(words))):
                if _matches_team(words[j].group(0), other):
                    between = text[first.end():words[j].start()]
                    m = _LETTER_PAIR_RE.match(between)
                    if m and not (m.group(1).isdigit() and m.group(3).isdigit()):
                        a = _LETTER_DIGITS.get(m.group(1), m.group(1))
                        b = _LETTER_DIGITS.get(m.group(3), m.group(3))
                        return f"{text[:first.end()]} {a} - {b} {text[words[j].start():]}"
                    break
    return text


def _repair_digit_in_known_name(text: str) -> str:
    teams = _pair_teams()
    if teams is None or not text:
        return text
    text = _letter_pair_between_known_names(text)
    aliases = sorted({a for a in teams[0] | teams[1] if len(a) >= 3 and a.isalpha() and a.isascii()},
                     key=len, reverse=True)
    if not aliases:
        return text
    out = []
    for token in text.split():
        chars = list(token)
        for m in _DIGIT_INSIDE_WORD_RE.finditer(token):
            i = m.start()
            for alias in aliases:
                n = len(alias)
                fixed = None
                for start in range(max(0, i - n + 2), min(i, len(token) - n + 1)):
                    window = token[start:start + n]
                    if all(c == a or k == i - start for k, (c, a) in enumerate(zip(window, alias))):
                        fixed = alias[i - start]
                        break
                if fixed is not None:
                    chars[i] = fixed
                    break
        token = "".join(chars)
        token = _last_letter_digit_after_score(token, aliases) or token
        out.append(_edge_digit_name(token, aliases) or _last_letter_digit_before_score(token, aliases) or token)
    return " ".join(out)


# P1-1377 : dernière lettre d'un sigle connu lue comme un chiffre ET score collé derrière (« GR42:1LIL205:00 » pour
# « GRA 2 : 1 LIL », bandeau clair 11 px CRF 44, RapidOCR 89 %) : le sigle est rendu seulement si une paire de score
# (tiret ou deux-points) suit immédiatement le chiffre mal lu ; le mot ne commence pas par une autre lettre.
_LAST_DIGIT_SCORE_RE = re.compile(r"^([A-Za-z]{2,})(\d)(\d{1,2}\s*[-–—:·•]\s*\d)")


def _last_letter_digit_before_score(token: str, aliases: list[str]) -> str | None:
    m = _LAST_DIGIT_SCORE_RE.match(token)
    if not m:
        return None
    head, digit = m.group(1), m.group(2)
    for alias in aliases:
        if len(alias) == len(head) + 1 and alias[:-1] == head and alias[-1].upper() in _EDGE_DIGIT_LETTERS.get(digit, ""):
            return alias + token[m.end(2):]
    return None


# P1-1382 : même défaut sur le sigle DE DROITE, collé entre le score et le chrono (« GRA2:1LI1205:00 » pour « GRA 2 : 1
# LIL 2Q 5:00 », bandeau clair 11 px CRF 44) : ni score ni chrono. Le sigle est rendu seulement si une paire de score à
# tiret / deux-points / point médian le précède immédiatement et qu'un chrono le suit (minutes collées comprises).
_LAST_DIGIT_AFTER_SCORE_RE = re.compile(r"(\d{1,2}\s*[-–—:·•]\s*\d{1,2})([A-Za-z]{2,})(\d)(?=\d{0,3}[:.]\d{2}(?!\d))")


def _last_letter_digit_after_score(token: str, aliases: list[str]) -> str | None:
    m = _LAST_DIGIT_AFTER_SCORE_RE.search(token)
    if not m:
        return None
    head, digit = m.group(2), m.group(3)
    for alias in aliases:
        if len(alias) == len(head) + 1 and alias[:-1] == head and alias[-1].upper() in _EDGE_DIGIT_LETTERS.get(digit, ""):
            return token[:m.start(2)] + alias + token[m.end(3):]
    return None


# P1-1370 : même défaut sur la PREMIÈRE ou la DERNIÈRE lettre d'un sigle connu lu seul (« 3 6RA 1 LIL 2nd 5:23 » pour
# « 3 GRA 1 LIL », bandeau sans tiret à petites lettres 360p CRF 44) : le 6 devenait le score de la seconde équipe (faux
# 3–6). Seulement un mot ENTIER de la longueur du nom, un seul chiffre, à son bord, qui ressemble à la lettre remplacée
# (6/G, 5/S, 0/O, 1/I ou L, 2/Z, 8/B, 7/T, 4/A), le reste identique au nom et n'étant pas lui-même un nom connu. Un
# score collé au nom (« 3GRA », « GRA3 ») est plus long que le nom : jamais touché.
_EDGE_DIGIT_LETTERS = {"6": "G", "5": "S", "0": "OQD", "1": "IL", "2": "Z", "8": "B", "7": "T", "4": "A"}


def _edge_digit_name(token: str, aliases: list[str]) -> str | None:
    if len(token) < 3 or sum(c.isdigit() for c in token) != 1:
        return None
    alias_set = set(aliases)
    for alias in aliases:
        if len(alias) != len(token):
            continue
        for i, rest in ((0, token[1:]), (len(token) - 1, token[:-1])):
            digit = token[i]
            letters = _EDGE_DIGIT_LETTERS.get(digit, "")
            other = alias[1:] if i == 0 else alias[:-1]
            if rest == other and alias[i].upper() in letters and other not in alias_set:
                return alias
    return None


# P1-1381 : « 20 » / « 30 » / « 40 » (« 2Q »… mal lu) juste devant le chrono (un caractère parasite toléré).
_QUARTER_AS_SCORE_RE = re.compile(r"(?<![\d:.,])[234]0\s*[(|]?\s*\d{1,2}[:.]\d{2}(?!\d)")


def parse_scoreboard_text(text: str) -> dict:
    normalized = " ".join((text or "").replace("\n", " ").split())
    normalized = _repair_digit_in_known_name(normalized)
    normalized = _unglue_known_team_digits(_unglue_status(_CLOCK_GLUED_SHOT_RE.sub(r"\1 \2", normalized)))
    canonical = _normalize_labels(_strip_shot_clock(_canonical_numeric_tokens(
        _GLUED_ORDINAL_ZERO_RE.sub(lambda m: f"{m.group(1)}º ", _unglue_known_zero(_unglue_period(normalized))))))
    if _PAREN_PAIR_RE.search(canonical):
        # P1-567 : paire entre parenthèses sans libellé (cumul aller-retour, score d'une autre rencontre) : retirée
        # seulement si deux autres nombres restent pour le score du match ; sinon rien changé.
        without_pairs = " ".join(_PAREN_PAIR_RE.sub(" ", canonical).split())
        if len(_extract_numbers(without_pairs)) >= 2:
            canonical = without_pairs
    # P2-544 (a) : « Q1 » mal lu (« A1 », « @1 », « QI », « QL », « Q| ») JUSTE devant le chrono, sans vrai libellé de
    # période ailleurs : période 1, et le « 1 » n'est jamais un score (« ER A1 5:37 ICWE 1 » donnait un faux 1–1).
    misread_period = not _REAL_PERIOD_LABEL_RE.search(canonical) and bool(_MISREAD_Q1_RE.search(canonical))
    if misread_period:
        canonical = _MISREAD_Q1_RE.sub(" Q1 ", canonical)
    elif not _REAL_PERIOD_LABEL_RE.search(canonical) and len(_MISREAD_QN_RE.findall(canonical)) == 1:
        canonical = _MISREAD_QN_RE.sub(lambda m: f" Q{m.group(1)} ", canonical)
    elif not _REAL_PERIOD_LABEL_RE.search(canonical) and len(_GLUED_MISREAD_QN_RE.findall(canonical)) == 1:
        unglued = _GLUED_MISREAD_QN_RE.sub(lambda m: f" Q{m.group(1)} {m.group(2)}:{m.group(4)} ", canonical)
        if _has_score_pair(_CLOCK_RE_FOR_PAIR.sub(" ", unglued)):
            canonical = " ".join(unglued.split())
    if len(_IMPOSSIBLE_MINUTES_RE.findall(canonical)) == 1:
        split = _IMPOSSIBLE_MINUTES_RE.sub(r" \1 \2:\3 ", canonical)
        if _has_score_pair(_CLOCK_RE_FOR_PAIR.sub(" ", split)):
            canonical = " ".join(split.split())
    period = _parse_period(canonical)
    expected_pair = None
    period_pair = None
    if period is None and not misread_period:
        canonical, expected_pair = _strip_label_between_known_teams(canonical)
        if expected_pair is None:
            canonical = _strip_label_before_stacked_teams(_strip_unknown_period_number(canonical))
    elif period is not None and not misread_period:
        # P1-1340 : période lue (« 2nd », « Q2 ») : les noms connus du match n'étaient jamais consultés → « 7 GRA 3 LIL 1
        # 2nd » (nombre parasite devant le premier nom) lu 7–3. La lecture n'est PAS modifiée ; seule la paire qui suit
        # les deux noms (ou se trouve entre eux) sert, plus bas, de score attendu.
        _unchanged, period_pair = _strip_label_between_known_teams(canonical)
    clock = _parse_clock(canonical)
    numbers = _extract_numbers(canonical)
    replay, break_flag, final = _broadcast_status(normalized)
    if UPCOMING_RE.search(fold(normalized)):
        # P1-558 : compte à rebours avant la reprise : ni la période annoncée ni le décompte ne sont lus (la période 2
        # de la frise commençait pendant la pause). Le score éventuel est lu comme sur un écran de pause.
        period = clock = None
        # P1-559 (b) : le décompte (souvent coupé par la zone : « NEXT: Q2 0:2 », « O:1 ») comptait dans les nombres et
        # le score affiché sur l'écran de pause n'était plus lu (« CNM 1-1 GWP NEXT: Q2 0:2 » → aucun score) : la
        # relecture dense s'arrêtait sur la pause et trois buts autour d'elle restaient deux fenêtres de 40 s.
        status_text = _UPCOMING_COUNTDOWN_RE.sub(" ", canonical)
        status_numbers = _extract_numbers(status_text)
    elif break_flag and not replay and period is None and clock is None:
        # P1-560 : écran de pause coupé par la zone (« CNM 0-1 GWP MI-TEMPS 3:0 », « FIN DU 1ER QU ») : le décompte
        # coupé et le numéro de la période terminée comptaient dans les nombres et le score de la pause n'était
        # jamais lu. Mêmes garde-fous : exactement deux nombres séparés par un tiret.
        status_text = _UPCOMING_COUNTDOWN_RE.sub(" ", _BREAK_ORDINAL_RE.sub(" ", canonical))
        status_numbers = _extract_numbers(status_text)
    else:
        status_text, status_numbers = canonical, numbers
    if (final or break_flag) and period is None and clock is None and _ZERO_IN_WORD_RE.search(status_text):
        # P1-880 : « FINAL R0UEN 11 - 5 NICE » : le zéro du nom comptait comme un troisième nombre.
        status_text = _ZERO_IN_WORD_RE.sub("O", status_text)
        status_numbers = _extract_numbers(status_text)
    home = away = None
    if misread_period:
        # Lecture douteuse : score retenu seulement avec EXACTEMENT deux nombres propres (chiffres isolés) —
        # « … ICWE 1 9! » ne devient jamais 1–9.
        tokens = _extract_number_tokens(canonical)
        if len(tokens) == 2 and all(clean for _n, clean in tokens):
            home, away = numbers[0], numbers[1]
        else:
            # P1-551 : « QI 7:40 28 CNM 1 0 GWP » (chrono de possession non étiqueté) : même règle stricte que plus bas.
            adjacent = _adjacent_pair_after_name(canonical)
            if adjacent is not None:
                home, away = adjacent
    elif (period is not None or clock is not None) and len(numbers) >= 2:
        home, away = numbers[0], numbers[1]
        # P2-550 : chrono de possession NON étiqueté entre le chrono et le score (« Q1 7:34 28 CNM 0-0 GWP ») : lu 28–0.
        # Plus de deux nombres et UNE seule paire « a - b » : cette paire est le score affiché.
        pairs = list(_SCORE_DASH_PAIR_RE.finditer(canonical)) if len(numbers) > 2 else []
        if len(pairs) == 1:
            home, away = (int(x) for x in re.findall(r"\d{1,2}", pairs[0].group(0)))
        elif not pairs:
            # P1-551 : même disposition SANS tiret (« Q1 7:28 28 CNM 1 0 GWP ») : lu 28–1. Exactement trois nombres
            # propres, le premier séparé des deux autres par un nom d'équipe, les deux autres côte à côte : ce sont
            # eux le score. Toute autre disposition : règle historique, rien deviné.
            adjacent = _adjacent_pair_after_name(canonical)
            if adjacent is not None:
                home, away = adjacent
        if period_pair is not None and (home, away) != period_pair:
            # P1-1340 : un autre score que celui qui suit les noms connus. La paire des noms est retenue seulement si
            # ses deux nombres sont des chiffres propres de la lecture et que le seul nombre en trop est HORS des noms
            # (avant le premier ou après le second) ; sinon aucun score (jamais un score fabriqué).
            home = away = None
            if len(numbers) == 3 and _period_pair_outside_noise(canonical, period_pair):
                home, away = period_pair
    elif (final or break_flag) and not replay and len(status_numbers) == 2 and _STATUS_SCORE_RE.search(status_text):
        # P1-539 : écran de fin / pause sans période ni chrono (« GRANVILLE 10 - 9 CNM FINAL ») : le score n'était jamais
        # lu, la ligne était jetée et un but à la sirène finale disparaissait. Seulement deux nombres séparés par un
        # tiret ; ces lignes ne créent jamais de but (elles bornent seulement une fenêtre à vérifier).
        home, away = status_numbers[0], status_numbers[1]
    # P2-550 (b) : zone qui coupe le bandeau au milieu du score (« Q1 7:28 28 CNM 1 - ») : le score est tronqué, le
    # chrono de possession devenait le score à domicile (faux 28–1, 24–1…). Aucun score sur une paire coupée.
    if home is not None and (period is not None or clock is not None) and _TRUNCATED_PAIR_RE.search(canonical):
        home = away = None
    if home is not None and _unread_zero_pair(normalized):
        home = away = None
    # P1-576 : équipes du match reconnues sur le bandeau : seul le score qui suit leurs noms est accepté (« CNM 4 PART 7
    # GWP 3 » ne devient jamais 4–7).
    if expected_pair is not None and home is not None and (home, away) != expected_pair:
        home = away = None
    # P1-1381 : « 2Q » (« 3Q », « 4Q ») lu « 20 » JUSTE devant le chrono, sans période lue (Tesseract, bandeau clair
    # « GRA 2 : 1 LIL 2Q 5:42 » à petites lettres) : « GRA 2 LIL 20 5:42 » devenait 2–20. Score « a – 20/30/40 » à
    # exactement deux nombres, a ≤ 9, le second collé devant le chrono : aucun score (le « 1 » est perdu, rien deviné).
    if (home is not None and period is None and clock is not None and len(numbers) == 2 and home <= 9
            and away in (20, 30, 40) and _QUARTER_AS_SCORE_RE.search(canonical)):
        home = away = None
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


# P1-554 : bloc score sur deux lignes (« CNM 0 » / « GWP 0 ») avec le chrono à côté (« Q1 5:31 ») dans la même
# incrustation : Tesseract lit le bloc d'une traite et mélange les lignes (« Sit gat 5:30 », « CNM Soy 5.15 we 2 C1 »).
# Sonde (incrustation en haut à gauche, public qui défile, 48 images) : 19 lectures sans score, 1 FAUX score (3–2 lu
# 2–1) et des chronos faux (5:25 lu 5:05). Ici la mise en page est retrouvée (composantes de la taille d'un caractère →
# mots → panneaux séparés par un grand écart horizontal → lignes d'un même panneau) et chaque ligne est relue seule,
# binarisée localement : 48/48 scores et chronos justes. Utilisé seulement quand un panneau a au moins deux lignes
# empilées ; la relecture n'est retenue qu'avec score + chrono/période et EXACTEMENT deux nombres propres.
def _layout_lines(img: np.ndarray):
    if img is None or img.size == 0 or img.ndim not in (2, 3):
        return None
    height, width = img.shape[:2]
    if height < 16 or width < 32:
        return None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    if (mask > 0).mean() > 0.5:
        mask = cv2.bitwise_not(mask)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    chars = [i for i in range(1, count)
             if 0.1 * height <= stats[i][3] <= 0.6 * height and stats[i][2] <= 0.25 * width and stats[i][4] >= 8]
    if len(chars) < 4:
        return None
    text_h = float(np.median([stats[i][3] for i in chars]))
    keep = np.isin(labels, chars).astype(np.uint8) * 255
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(text_h * 0.8)), 1))
    count2, _, stats2, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(keep, cv2.MORPH_CLOSE, kernel), 8)
    words = sorted((tuple(int(v) for v in s[:4]) for s in stats2[1:] if s[3] >= 0.6 * text_h), key=lambda b: b[0])
    if not 2 <= len(words) <= 10:
        return None
    panels = [[words[0]]]
    right = words[0][0] + words[0][2]
    for box in words[1:]:
        if box[0] - right >= 1.5 * text_h:
            panels.append([box])
        else:
            panels[-1].append(box)
        right = max(right, box[0] + box[2])
    lines, stacked = [], False
    for panel in panels:
        rows: list[list] = []
        for box in sorted(panel, key=lambda b: b[1] + b[3] / 2):
            cy = box[1] + box[3] / 2
            if rows and abs(cy - rows[-1][0]) < 0.5 * text_h:
                rows[-1][1].append(box)
            else:
                rows.append([cy, [box]])
        stacked = stacked or len(rows) >= 2
        for _cy, row in rows:
            x1, y1 = min(b[0] for b in row), min(b[1] for b in row)
            x2, y2 = max(b[0] + b[2] for b in row), max(b[1] + b[3] for b in row)
            lines.append((x1, y1, x2 - x1, y2 - y1))
    if not stacked:
        return None
    return lines, text_h, gray


def _layout_line_read(img: np.ndarray) -> tuple[str, float] | None:
    layout = _layout_lines(img)
    if layout is None:
        return None
    lines, text_h, gray = layout
    pad = max(8, int(text_h))
    texts, confs = [], []
    for x, y, w, h in lines:
        crop = gray[max(0, y - 3):y + h + 3, max(0, x - 3):x + w + 3]
        factor = max(1.0, 48.0 / max(1, h))
        crop = cv2.resize(crop, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
        binary = cv2.threshold(crop, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
        edge = np.concatenate([binary[0], binary[-1], binary[:, 0], binary[:, -1]])
        if (edge > 0).mean() < 0.5:  # fond sombre : texte noir sur blanc pour Tesseract
            binary = cv2.bitwise_not(binary)
        binary = cv2.copyMakeBorder(binary, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)
        text, conf = _ocr_once(binary, "--psm 7")
        if text:
            texts.append(text)
            confs.append(conf)
    if not texts:
        return None
    return " ".join(texts), float(np.mean(confs))


def _clean_score_read(text: str) -> bool:
    """Score lu avec chrono ou période et EXACTEMENT deux nombres propres (chiffres isolés)."""
    parsed = parse_scoreboard_text(text)
    if parsed["home_score"] is None or (parsed["clock_seconds"] is None and parsed["period"] is None):
        return False
    canonical = _normalize_labels(_strip_shot_clock(_canonical_numeric_tokens(parsed["normalized_text"])))
    tokens = _extract_number_tokens(canonical)
    return len(tokens) == 2 and all(clean for _n, clean in tokens)


# P1-1335 : banc du bandeau sous le moteur du site (RapidOCR). En 360p, une zone d'une seule ligne de ~21 px de haut
# (lettres de ~13 px) : le détecteur ne voit qu'une partie du texte (« P25:35 » pour « GRANVILLE 3 - 1 LILLE P2 5:35 ») ou
# rien → 0 score lu sur toute la vidéo, alors que Tesseract lisait 8/8. Une zone plus basse que 32 px est agrandie
# (jusqu'à ~64 px de haut, 960 px de large au plus) et relue ; les zones plus hautes sont lues telles quelles.
_SMALL_BAND_H = 32
_SMALL_BAND_TARGET_H = 64


def _small_band_upscaled(img: np.ndarray) -> np.ndarray:
    if img is None or img.size == 0:
        return img
    height, width = img.shape[:2]
    if height >= _SMALL_BAND_H or height < 8:
        return img
    scale = min(_SMALL_BAND_TARGET_H / height, 960.0 / max(1, width), 4.0)
    if scale < 1.25:
        return img
    return cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)


def _band_rank(text: str, confidence: float) -> tuple[bool, float]:
    return parse_scoreboard_text(text)["home_score"] is not None, _ocr_utility(text, confidence) if text else 0.0


def _onnx_with_rescale(img: np.ndarray) -> tuple[str, float]:
    """P1-837 : en 720p, le moteur ne détecte pas un « 0 » isolé entre deux textes (« ROUEN 0 Q1 7:59 NICE ») : le 0–0 et le
    1–0 du début n'étaient jamais lus, donc ni le premier but. Les DEUX équipes du match, un chrono ou une période, mais moins
    de deux nombres : l'image est relue à une autre échelle ; retenu seulement avec la même période, le même chrono et
    exactement deux nombres, dont celui déjà lu."""
    text, confidence = _onnx_image(img)
    bigger = _small_band_upscaled(img)
    if bigger is not img:
        # Agrandie, une zone mal vue est souvent lue en entier, mais une zone déjà bien lue peut perdre un libellé
        # (« 2Q6:08 » relu « 206:08 ») : la lecture avec un score l'emporte, puis la plus utile (chrono, période…).
        again, conf = _onnx_image(bigger)
        if _band_rank(again, conf) > _band_rank(text, confidence):
            text, confidence, img = again, conf, bigger
    teams = _KNOWN_TEAMS.get()
    if not text or teams is None or min(img.shape[:2]) < 24:
        return text, confidence
    first = parse_scoreboard_text(text)
    if first["home_score"] is not None or len(first["numbers"]) >= 2 or (
            first["clock_seconds"] is None and first["period"] is None):
        return text, confidence
    words = re.findall(r"[A-Z]{2,}", _ascii_fold(text))
    # P1-1335 : bandeau à logos sans nom (« [logo] 3 / [logo] 1 / Q2 5:36 », 360p) : aucun mot à contrôler ; les petits
    # chiffres isolés ne sont vus par le détecteur qu'agrandis ×2. Mêmes conditions de retenue ci-dessous.
    if words and not all(any(word in side or (len(word) >= 3 and any(a.startswith(word) for a in side)) for word in words)
               for side in teams):
        return text, confidence
    for scale in (0.7, 1.5, 2.0):
        if scale > 1 and max(img.shape[:2]) * scale > 960:
            continue  # réduite ensuite à 960 px : rien de plus à voir
        again, conf = _onnx_image(cv2.resize(img, None, fx=scale, fy=scale,
                                             interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC))
        second = parse_scoreboard_text(again)
        if (second["home_score"] is not None and len(second["numbers"]) == 2
                and (second["clock_seconds"], second["period"]) == (first["clock_seconds"], first["period"])
                and all(n in second["numbers"] for n in first["numbers"])):
            return again, conf
    return text, confidence


# P2-1281 : un score d'équipe à partir de 20 buts déclenche la relecture par les autres prétraitements (jamais un refus).
_DOUBTFUL_SCORE = 20


def _retry_variants(variants, text: str, conf: float) -> tuple[str, float] | None:
    """P2-1281 : bandeau CLAIR (texte sombre, score « 3 : 2 ») sous H.264 : la 1re lecture « GRA 33:2LIL 2Q 1:44 »
    (deux-points lu « 3 ») avait un chrono, donc aucun autre prétraitement n'était tenté, alors que le seuillage d'Otsu
    lisait « GRA 3: 2 LIL 2Q 1:44 ». Appelé seulement quand la 1re lecture a un chrono ou une période et un score d'au
    moins 20 buts (aucun coût ajouté sinon) : les deux prétraitements suivants sont lus. Une lecture la remplace
    seulement si elle a un score sous 20 buts avec chrono ou période, ET un score propre (deux nombres isolés) ou une
    confiance au moins égale. Sinon ``None`` (lecture d'origine gardée, rien deviné)."""
    from itertools import islice
    best = None
    for variant in islice(variants, 2):
        t, c = _ocr_once(variant, "--psm 7")
        p = parse_scoreboard_text(t)
        if p["home_score"] is None or (p["clock_seconds"] is None and p["period"] is None):
            continue
        if max(p["home_score"], p["away_score"] or 0) >= _DOUBTFUL_SCORE:
            continue
        if not (_clean_score_read(t) or c >= conf):
            continue
        utility = _ocr_utility(t, c)
        if best is None or utility > best[2]:
            best = (t, min(1.0, max(0.0, c)), utility)
    return (best[0], best[1]) if best else None


def _ocr_image_plain(img: np.ndarray) -> tuple[str, float]:
    # Small hosted instances can use the bounded in-process backend instead of
    # starting many Tesseract subprocesses for every cropped scoreboard.
    if os.getenv("AQUAMETRIC_OCR_BACKEND", "auto").lower() == "rapidocr" and _onnx_engine() is not None:
        return _onnx_with_rescale(img)
    if not tesseract_available():
        return _onnx_with_rescale(img)
    variants = iter(_iter_variants(img))
    first = next(variants, None)
    if first is None:
        return "", 0.0
    text, conf = _ocr_once(first, "--psm 7")
    parsed = parse_scoreboard_text(text)
    # P1-532 : deux nombres sans chrono ni période (« GRANVILLE 1 - 0 CNM », ligne du haut d'un tableau sur deux
    # lignes) ne donnent aucun score exploitable (``parse_scoreboard_text`` exige période ou chrono) : on continue.
    # P2-548 : un chrono lu avec UN seul autre nombre (« Ms 2 ar 5:38 ») est un score sur deux lignes à moitié lu :
    # on continue (autres prétraitements, lecture en bloc, texte épars) au lieu de s'arrêter sans score.
    half_score = parsed["home_score"] is None and len(parsed["numbers"]) == 1
    fast = bool(text) and ((parsed["clock_seconds"] is not None and not half_score)
                           or (parsed["period"] is not None and len(parsed["numbers"]) >= 2))
    if fast and _clean_score_read(text):
        if max(parsed["home_score"] or 0, parsed["away_score"] or 0) < _DOUBTFUL_SCORE:
            return text, min(1.0, conf)
        better = _retry_variants(variants, text, conf)
        return better if better is not None else (text, min(1.0, conf))
    # P1-554 : pas de score (chrono seul : « Sie $ at 5:20 »), ou score tiré de nombres douteux (« C1 », « Soy ») :
    # relecture ligne par ligne si l'image est un bloc sur deux lignes (sinon aucun appel OCR de plus). Retenue seulement si elle donne un score propre avec chrono ou période.
    layout = _layout_line_read(img)
    if layout is not None and _clean_score_read(layout[0]):
        return layout[0], min(1.0, max(0.0, layout[1]))
    from itertools import islice
    if fast:
        if max(parsed["home_score"] or 0, parsed["away_score"] or 0) >= _DOUBTFUL_SCORE:
            better = _retry_variants(variants, text, conf)
            if better is not None:
                return better
        return _second_reading(img, text, min(1.0, conf))
    best_text, best_conf, best_utility = text, conf, conf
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
    # P2-548 : score sur deux lignes à gauche et chrono à droite DANS la même incrustation : « --psm 7 » mélange les
    # lignes (« oN at 5:3 ») et « --psm 6 » en perd une (« fete Q1 5:39 GWP 1 ») ; le mode « texte épars » (psm 11)
    # lit chaque bloc (« CNM 2 GWP 1 Q1 5:39 », 92 %). Tenté seulement si aucun score n'est encore lu ; la lecture
    # gardée reste celle de meilleure utilité (le score exige toujours chrono ou période, P1-532).
    if parse_scoreboard_text(best_text)["home_score"] is None:
        for variant in tried[:2]:
            t, c = _ocr_once(variant, "--psm 11")
            # Le mode épars peut dédoubler un chiffre (« CNM 2 5 GWP 1 Q1 5:36 ») : retenu seulement avec EXACTEMENT
            # deux nombres hors chrono (aucun choix à deviner entre trois nombres).
            if len(parse_scoreboard_text(t)["numbers"]) != 2:
                continue
            utility = _ocr_utility(t, c)
            if utility > best_utility:
                best_text, best_conf, best_utility = t, c, utility
    return _second_reading(img, best_text, min(1.0, max(0.0, best_conf)))


# P2-1300 : bandeau dont les équipes sont des LOGOS de couleur (écusson, rond) collés au score. Tesseract lit le logo
# comme un caractère (« ‘12 - 1002 6:00 » pour « [écusson] 2 - 1 [rond] Q2 6:00 », « m2 mi Q2 6:00 » pour un bandeau
# empilé) : aucun score, ou un score faux (12–1). Relecture une seule fois avec les taches de couleur saturée effacées.
_LOGO_SAT, _LOGO_VAL = 110, 70
_LOGO_SOLIDITY = 0.35


def _logo_masked(img: np.ndarray) -> np.ndarray | None:
    """Copie de ``img`` où chaque tache de couleur saturée de la taille d'un logo est remplacée (enveloppe convexe,
    morceaux d'une même teinte proches regroupés : l'écusson coupé par une bande blanche est effacé entier) par la
    couleur médiane du reste du bandeau. Grandes surfaces (eau, fond coloré du bandeau) jamais touchées. ``None`` si
    aucune tache."""
    if img is None or img.ndim != 3 or img.shape[2] != 3 or min(img.shape[:2]) < 12:
        return None
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    saturated = ((hsv[..., 1] >= _LOGO_SAT) & (hsv[..., 2] >= _LOGO_VAL)).astype(np.uint8)
    if not saturated.any():
        return None
    h, w = img.shape[:2]
    min_area = max(12, int((h * 0.12) ** 2))
    gap = max(3, int(h * 0.25)) | 1
    hue = hsv[..., 0].astype(np.int16)
    fill = np.zeros((h, w), np.uint8)
    specks = np.zeros((h, w), np.uint8)
    # Bandes de teinte de 30° se chevauchant de 15° : une tache dont la teinte est à cheval sur deux bandes (rouge vers
    # 0°/180°, jaune vers 30°) est entière dans au moins l'une d'elles.
    for low in range(0, 180, 15):
        part = saturated & (((hue - low) % 180) < 30).astype(np.uint8)
        if not part.any():
            continue
        count, labels, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(part, np.ones((gap, gap), np.uint8)), 8)
        for i in range(1, count):
            _x, _y, bw, bh, _a = stats[i]
            if bw > w * 0.5 or bw * bh > 0.4 * w * h:
                continue
            own = ((labels == i) & (part > 0)).astype(np.uint8)
            if int(own.sum()) < min_area:
                continue
            hull = cv2.convexHull(cv2.findNonZero(own))
            # P2-1305 : tache ÉPARSE (liseré bleuté laissé par la compression autour des chiffres blancs, regroupé par la
            # dilatation) : son enveloppe convexe couvrait le haut du chrono (« 4:31 » relu « 4:21 »). Seuls ses propres
            # pixels colorés sont effacés, sans marge : un chiffre blanc n'est jamais touché.
            if own.sum() < _LOGO_SOLIDITY * max(1.0, cv2.contourArea(hull)):
                specks |= own
                continue
            cv2.fillConvexPoly(fill, hull, 1)
    if not fill.any():
        return None
    grow = max(3, int(h * 0.08)) | 1
    fill = cv2.dilate(fill, np.ones((grow, grow), np.uint8)) | specks
    rest = img[fill == 0]
    if rest.size == 0:
        return None
    out = img.copy()
    out[fill == 1] = np.median(rest, axis=0).astype(img.dtype)
    return out


def _logo_masked_read(img: np.ndarray, text: str, conf: float) -> tuple[str, float] | None:
    """P2-1300 : appelé seulement si la lecture a un chrono ou une période (bandeau présent) mais pas de score propre
    (aucun score, nombres douteux, ou score d'au moins 20 buts) et que l'image a des taches de couleur. La relecture
    sans les logos remplace la lecture seulement si elle donne un score PROPRE (exactement deux nombres isolés) sous
    20 buts avec chrono ou période ; sinon ``None`` (lecture d'origine gardée, rien deviné)."""
    parsed = parse_scoreboard_text(text)
    if parsed["clock_seconds"] is None and parsed["period"] is None:
        return None
    # P2-1305 : un score propre à deux chiffres (« 2-10 Q2 5:35 ») peut venir d'un rond collé au score lu « 0 » (« 2 - 1● ») :
    # relu sans les logos, mais seulement corrigé si TOUTES les relectures (au moins deux) retirent ce chiffre.
    glued_suspect = (parsed["home_score"] is not None and _clean_score_read(text)
                     and 10 <= max(parsed["home_score"], parsed["away_score"] or 0) < _DOUBTFUL_SCORE)
    # P1-1345 : score propre lu à ≥ 65 % mais avec des bribes d'une ou deux lettres (logo lu « il », « Hl ») : relu sans
    # les logos SEULEMENT pour vérifier (« — 2 il 4 Q2 5:56 » pour 2–1, relu « 2 1 Q2 5:56 ») ; jamais remplacé.
    noise_suspect = (parsed["home_score"] is not None and _clean_score_read(text) and not glued_suspect
                     and conf >= _RETAINED_CONF and _logo_noise_tokens(text))
    if (parsed["home_score"] is not None and _clean_score_read(text)
            and max(parsed["home_score"], parsed["away_score"] or 0) < _DOUBTFUL_SCORE and not glued_suspect
            and not noise_suspect):
        return None
    masked = _logo_masked(img)
    if masked is None:
        return None
    reads = [_ocr_image_plain(masked)]
    if os.getenv("AQUAMETRIC_OCR_BACKEND", "auto").lower() != "rapidocr" and tesseract_available():
        # Le 1er prétraitement garde parfois un liseré du logo (« 3B -=2 Q2 4:56 ») : les seuillages suivants le lisent
        # propre (« 3-2 Q2 4:56 »). Ils servent aussi de contre-lecture.
        reads += [_ocr_once(variant, "--psm 7") for variant in _variants(masked)[1:3]]
    clean = []
    for again, again_conf in reads:
        again = _period_digit_before_clock(again, parsed)
        second = parse_scoreboard_text(again)
        if second["home_score"] is None or second["away_score"] is None or not _clean_score_read(again):
            continue
        if max(second["home_score"], second["away_score"]) >= _DOUBTFUL_SCORE:
            continue
        if None not in (second["clock_seconds"], parsed["clock_seconds"]) and \
                second["clock_seconds"] != parsed["clock_seconds"]:
            continue
        clean.append(((second["home_score"], second["away_score"]), again, again_conf))
    scores = {score for score, _t, _c in clean}
    had_score = parsed["home_score"] is not None and parsed["away_score"] is not None
    contradicted = (had_score and clean and (noise_suspect or not _clean_score_read(text))
                    and not any(_logo_glued(parsed["home_score"], h) and _logo_glued(parsed["away_score"], a)
                                for (h, a), _t, _c in clean))
    if noise_suspect:
        return _contradicted(text, conf) if contradicted else None
    # Relectures propres en désaccord sur le score : rien n'est choisi (le score retenu exige ensuite, comme toute
    # lecture, d'être relu à l'identique sur d'autres images).
    if len(scores) != 1:
        return _contradicted(text, conf) if contradicted else None
    (home, away), = scores
    # Un seul des deux nombres peut perdre son chiffre collé (un vrai 12–10 n'est jamais relu 2–1).
    if glued_suspect and (((home != parsed["home_score"]) + (away != parsed["away_score"])) != 1 or len(clean) < 2):
        return None
    if had_score and not (_logo_glued(parsed["home_score"], home) and _logo_glued(parsed["away_score"], away)):
        # La 1re lecture avait un score : la relecture doit le confirmer, ou seulement retirer le chiffre parasite
        # lu sur le logo collé (« 12 – 1 » → 2–1). Jamais un autre score (« 3–2 » relu « 2–2 » refusé).
        # P2-1305 : seule exception, la 1re lecture a pris ses deux nombres DE PART ET D'AUTRE du chrono (« CE - 1@ 02
        # 6:00 7 » : écusson lu « CE », bruit « 7 » après le chrono → 1–7) alors qu'au moins deux relectures sans logos,
        # toutes d'accord, lisent les deux nombres AVANT le chrono (« 2-1 Q2 6:00 ») : la paire de la 1re lecture ne
        # correspond pas à la disposition du bandeau. Un bandeau « 3 Q2 6:00 1 » relu ainsi garde sa lecture.
        straddled = _score_sides_of_clock(text, parsed) == (1, 1)
        if not (straddled and len(clean) >= 2
                and all(_score_sides_of_clock(t, parse_scoreboard_text(t)) == (2, 0) for _s, t, _c in clean)):
            return _contradicted(text, conf) if contradicted else None
    _score, again, again_conf = max(clean, key=lambda item: item[2])
    return again, min(1.0, max(0.0, again_conf))


# P1-1345 : bandeau à logos empilés sous forte compression (Tesseract) : « TE \5 1 Q2 5:29 » (logo lu « TE », 3 lu « \5 »)
# donnait 5–1 à 75 %, au-dessus du seuil de retenue (65 %), alors que toutes les relectures sans les logos lisent un autre
# score (« 2 1 », « 3 1 2 5:29 »). Aucune relecture n'est substituée (règle P2-1300 : jamais un autre score), mais une
# 1re lecture NON propre que toutes les relectures propres contredisent n'est plus présentée comme sûre : confiance
# ramenée sous le seuil (lecture gardée, « à vérifier », jamais retenue seule comme score).
_CONTRADICTED_CONF = 0.5


_PERIOD_SUFFIXES = {"st", "nd", "rd", "th", "ot", "so", "ps", "er", "e", "me"}


def _logo_noise_tokens(text: str) -> bool:
    """Bribe d'une ou deux lettres isolée (logo lu comme un caractère : « il », « Hl », « o »), hors suffixes de période."""
    return any(re.fullmatch(r"[^\W\d_]{1,2}", tok) and tok.lower() not in _PERIOD_SUFFIXES and tok.upper() not in {"Q", "P"}
               for tok in text.split())


def _period_digit_before_clock(again: str, parsed: dict) -> str:
    """P1-1345 : relecture sans logos qui perd le « Q » de la période (« 3 1 2 5:29 » pour « 3 1 Q2 5:29 ») : si la 1re
    lecture a lu la période p ET le même chrono, le chiffre p seul juste devant ce chrono est la période (« Q2 »)."""
    period, clock = parsed["period"], parsed["clock_seconds"]
    if period is None or clock is None:
        return again
    second = parse_scoreboard_text(again)
    if second["period"] is not None or second["clock_seconds"] != clock:
        return again
    fixed = re.sub(rf"(?<![\d:.])\b{int(period)}(\s+)(?=\d{{1,2}}\s*:\s*\d{{2}}(?!\d))", rf"Q{int(period)}\1", again, count=1)
    if fixed == again:
        return again
    check = parse_scoreboard_text(fixed)
    return fixed if check["period"] == period and check["clock_seconds"] == clock else again


_RETAINED_CONF = 0.65  # seuil de retenue d'un score (analysis_diagnostics)


def _contradicted(text: str, conf: float) -> tuple[str, float] | None:
    """Seule une lecture qui serait prise pour sûre (≥ 65 %) est ramenée sous le seuil ; les autres restent telles quelles."""
    return (text, _CONTRADICTED_CONF) if conf >= _RETAINED_CONF else None


def _score_sides_of_clock(text: str, parsed: dict) -> tuple[int, int] | None:
    """P2-1305 : nombres candidats au score avant / après le chrono (le numéro de période juste devant le chrono
    retiré). ``None`` sans chrono."""
    canonical = _normalize_labels(_strip_shot_clock(_canonical_numeric_tokens(parsed["normalized_text"])))
    clocks = list(re.finditer(r"(?<!\d)\d{1,2}\s*[:.]\s*\d{2}(?!\d)", canonical))
    if parsed["clock_seconds"] is None or not clocks:
        return None
    head = canonical[:clocks[-1].start()]
    if parsed["period"] is not None:
        # « Q2 » mal lu « 02 » juste devant le chrono (P2-1280) : ce n'est pas un score.
        head = re.sub(rf"(?<!\d)0{parsed['period']}\s*$", " ", head)
    return len(_extract_number_tokens(head)), len(_extract_number_tokens(canonical[clocks[-1].end():]))


def _logo_glued(first: int, again: int) -> bool:
    """Nombre de la 1re lecture = nombre relu, éventuellement précédé ou suivi d'un chiffre parasite (logo lu « 1 »)."""
    a, b = str(first), str(again)
    return a == b or (len(a) == len(b) + 1 and (a.endswith(b) or a.startswith(b)))


def ocr_image(img: np.ndarray) -> tuple[str, float]:
    text, conf = _ocr_image_plain(img)
    if text:
        better = _logo_masked_read(img, text, conf)
        if better is not None:
            return better
    return text, conf



def _second_reading(img: np.ndarray, text: str, confidence: float) -> tuple[str, float]:
    """P1-858 : Tesseract a lu un chrono ou une période mais AUCUN score (petits chiffres : « ROUEN @-Q@NICE Q1 7:58 ») :
    relu par RapidOCR, déjà installé avec le site. Retenu seulement s'il donne un score avec exactement deux
    nombres et ne contredit ni le chrono ni la période déjà lus."""
    first = parse_scoreboard_text(text)
    if first["home_score"] is not None or (first["clock_seconds"] is None and first["period"] is None):
        return text, confidence
    if os.getenv("AQUAMETRIC_OCR_BACKEND", "auto").lower() == "tesseract" or _onnx_engine() is None:
        return text, confidence
    again, conf = _onnx_with_rescale(img)
    second = parse_scoreboard_text(again)
    if second["home_score"] is not None and len(second["numbers"]) == 2 and all(first[key] is None or first[key] == second[key] for key in ("clock_seconds", "period")):
        return again, conf
    return text, confidence


def _ocr_utility(text: str, conf: float) -> float:
    p = parse_scoreboard_text(text)
    if p["clock_seconds"] is None and not p["period"] and len(p["numbers"]) < 2:
        # P1-546 : ni chrono, ni période, ni deux nombres = rien d'exploitable. « C 2 » lu à 86 % (une seule ligne
        # d'un score sur deux lignes) l'emportait sur la lecture en bloc « CNM 2 > GWP 1 » à 55 % : score jamais lu.
        return conf * 0.5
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
        candidates = list(rois)[:3]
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


def _observation(second: float, roi_name: str, text: str, confidence: float, parsed: dict) -> ScoreboardObservation:
    return ScoreboardObservation(
        second=round(float(second), 2), roi_name=roi_name,
        raw_text=text, normalized_text=parsed["normalized_text"],
        ocr_confidence=round(confidence, 3), period=parsed["period"],
        clock_seconds=parsed["clock_seconds"], numbers=parsed["numbers"],
        home_score=parsed["home_score"], away_score=parsed["away_score"],
        is_replay=bool(parsed["is_replay"]), is_break=bool(parsed["is_break"]), is_final=bool(parsed["is_final"]),
    )


def _same_edge(a: dict, b: dict) -> bool:
    return abs(float(a["y"]) - float(b["y"])) < 0.05 and abs(float(a["h"]) - float(b["h"])) < 0.05


def _split_scoreboard(second: float, reads: list[tuple[dict, str, float, dict]], frame: np.ndarray,
                      extra: list[dict]) -> ScoreboardObservation | None:
    """P1-542 : bandeau scindé — score des deux équipes d'un côté (souvent sur deux lignes, sans chrono) et
    période + chrono de l'autre côté de l'image. Aucune zone ne contenait les deux : 0 lecture du score sur une
    vidéo au tableau net. On assemble UNE partie « exactement deux nombres, ni chrono ni période » et UNE partie
    « chrono ou période, sans score » lues sur la même image, sur le même bord (haut ou bas). Jamais deviné : les
    deux textes sont des lectures réelles ; confiance = moyenne pondérée par le nombre de mots, comme pour une zone
    unique (moyenne des confiances des mots lus)."""
    def score_part(parsed):
        return parsed["clock_seconds"] is None and parsed["period"] is None and len(parsed["numbers"]) == 2

    def clock_part(parsed):
        return (parsed["clock_seconds"] is not None or parsed["period"] is not None) and parsed["home_score"] is None

    scores = [r for r in reads if score_part(r[3])]
    if not scores:
        return None
    score_roi, score_text, score_conf, _ = max(scores, key=lambda r: r[2])
    clocks = [r for r in reads if clock_part(r[3]) and r[0] is not score_roi and _same_edge(r[0], score_roi)]
    if not clocks:
        for roi_info in extra:
            if not _same_edge(roi_info, score_roi):
                continue
            rect = tuple(float(roi_info[k]) for k in ("x", "y", "w", "h"))
            text, confidence = ocr_image(_roi(frame, rect))
            parsed = parse_scoreboard_text(text)
            if clock_part(parsed):
                clocks.append((roi_info, text, confidence, parsed))
                break
    if not clocks:
        return None
    clock_roi, clock_text, clock_conf, clock_parsed = max(clocks, key=lambda r: r[2])
    score_parsed = parse_scoreboard_text(score_text)
    # Chaque partie est analysée SEULE : concaténées, « GWP 2 » + « QT 9:35 » donnaient « 2 QT » = période 2.
    merged = f"{score_text} | {clock_text}"
    parsed = {
        "normalized_text": f"{score_parsed['normalized_text']} | {clock_parsed['normalized_text']}",
        "period": clock_parsed["period"],
        "clock_seconds": clock_parsed["clock_seconds"],
        "numbers": list(score_parsed["numbers"]),
        "home_score": score_parsed["numbers"][0],
        "away_score": score_parsed["numbers"][1],
        "is_replay": score_parsed["is_replay"] or clock_parsed["is_replay"],
        "is_break": score_parsed["is_break"] or clock_parsed["is_break"],
        "is_final": score_parsed["is_final"] or clock_parsed["is_final"],
    }
    name = f"{score_roi.get('name', 'candidate')}+{clock_roi.get('name', 'candidate')}"
    ws, wc = max(1, len(score_text.split())), max(1, len(clock_text.split()))
    return _observation(second, name, merged, (score_conf * ws + clock_conf * wc) / (ws + wc), parsed)


def _joined_band(second: float, reads: list[tuple[dict, str, float, dict]], frame: np.ndarray,
                 extra: list[dict]) -> ScoreboardObservation | None:
    """P1-836 : bandeau d'une seule ligne plus long que chaque zone (« ROUEN 1 - 0 NICE   2ND QUARTER 4:11 ») : le score dans
    une zone, le chrono dans une autre, jamais les deux → aucun score de toute la vidéo. Les deux zones sont relues d'un seul
    tenant, à la hauteur de celle du score ; retenu seulement si cette lecture redonne EXACTEMENT le score de l'une et le chrono
    de l'autre."""
    def level(score_roi, clock_roi):
        y, h = float(score_roi["y"]), float(score_roi["h"])
        top, bottom = max(y, float(clock_roi["y"])), min(y + h, float(clock_roi["y"]) + float(clock_roi["h"]))
        return h > 0 and bottom - top >= 0.6 * h

    scores = [r for r in reads if r[3]["clock_seconds"] is None and len(r[3]["numbers"]) >= 2]
    if not scores:
        return None
    score_roi, _text, _conf, score = max(scores, key=lambda r: r[2])
    clocks = [r for r in reads if r[3]["clock_seconds"] is not None and level(score_roi, r[0])]
    if not clocks:
        for roi_info in extra:
            if level(score_roi, roi_info):
                text, confidence = ocr_image(_roi(frame, tuple(float(roi_info[k]) for k in ("x", "y", "w", "h"))))
                parsed = parse_scoreboard_text(text)
                if parsed["clock_seconds"] is not None:
                    clocks.append((roi_info, text, confidence, parsed))
                    break
    if not clocks:
        return None
    clock_roi, _text, _conf, clock = max(clocks, key=lambda r: r[2])
    left = min(float(score_roi["x"]), float(clock_roi["x"]))
    right = max(float(r["x"]) + float(r["w"]) for r in (score_roi, clock_roi))
    text, confidence = ocr_image(_roi(frame, (left, float(score_roi["y"]), right - left, float(score_roi["h"]))))
    parsed = parse_scoreboard_text(text)
    if (parsed["home_score"], parsed["away_score"]) != tuple(score["numbers"][:2]):
        return None
    if parsed["clock_seconds"] != clock["clock_seconds"]:
        return None
    name = f"{score_roi.get('name', 'candidate')}+{clock_roi.get('name', 'candidate')}"
    return _observation(second, name, text, confidence, parsed)


# P1-1370 : zone détectée automatiquement au ras d'un bandeau à petites lettres (11 px, 360p, CRF 44 : zone de 22 px de
# haut, bords gauche / droit sur le texte) : le moteur ne lisait que « GRA2 LIL Q25:38 » / « Q25:28 », score perdu sur
# 8 images sur 8. Zone de moins de 32 px de haut lue sans score : relue sur la même image avec une marge (20 % puis 40 %
# de sa hauteur, au moins 4 px) ; gardée seulement si cette relecture donne un score (lecture réelle, jamais devinée ;
# la retenue exige ensuite, comme toujours, des lectures répétées).
_SMALL_ZONE_PX = 32


def _padded_small_zone(second: float, frame: np.ndarray, primary: list[dict]) -> ScoreboardObservation | None:
    fh, fw = frame.shape[:2]
    for roi_info in primary:
        x, y, rw, rh = (float(roi_info[k]) for k in ("x", "y", "w", "h"))
        zone_h = rh * fh
        if zone_h <= 0 or zone_h >= _SMALL_ZONE_PX:
            continue
        for share in (0.2, 0.4):
            pad = max(4.0, share * zone_h)
            px, py = pad / fw, pad / fh
            x1, y1 = max(0.0, x - px), max(0.0, y - py)
            rect = (x1, y1, min(1.0, x + rw + px) - x1, min(1.0, y + rh + py) - y1)
            text, confidence = ocr_image(_roi(frame, rect))
            parsed = parse_scoreboard_text(text)
            if parsed["home_score"] is not None:
                return _observation(second, str(roi_info.get("name", "candidate")), text, confidence, parsed)
    return None


_CUT_CLOCK_RE = re.compile(r"(\d{1,2})\s*[:.]\s*(\d?)\s*$")


def _widened_cut_band(second: float, frame: np.ndarray, reads: list[tuple[dict, str, float, dict]],
                      best: ScoreboardObservation) -> ScoreboardObservation | None:
    """P1-2311 : bandeau d'une ligne coupé au bord droit de la zone (« GRANVILLE 1 - 0 LILLE Q2 5:4 », zone « top_wide »
    à 72 % de la largeur, chrono tout à droite) : score et période lus, chrono perdu → les actions d'un journal ne pouvaient
    pas être datées au tableau, ni les contrôles fondés sur le chrono faits. La même zone est relue élargie jusqu'au bord
    droit de l'image, à la même hauteur ; gardé seulement si cette lecture réelle redonne le même score, la même période
    et un chrono qui prolonge le début lu (« 5:4 » → « 5:47 »). Jamais deviné."""
    for roi_info, text, _confidence, parsed in reads:
        if text != best.raw_text or parsed["home_score"] is None or parsed["clock_seconds"] is not None:
            continue
        m = _CUT_CLOCK_RE.search(str(text or ""))
        if not m and parsed["period"] is None:
            return None
        x, y, rw, rh = (float(roi_info[k]) for k in ("x", "y", "w", "h"))
        if x + rw >= 0.98:
            return None
        wide_text, confidence = ocr_image(_roi(frame, (x, y, 1.0 - x, rh)))
        wide = parse_scoreboard_text(wide_text)
        if (wide["home_score"], wide["away_score"]) != (parsed["home_score"], parsed["away_score"]):
            return None
        if wide["clock_seconds"] is None or (parsed["period"] is not None and wide["period"] != parsed["period"]):
            return None
        if m:
            minutes, tens = int(m.group(1)), m.group(2)
            clock = int(wide["clock_seconds"])
            if clock // 60 != minutes or (tens and (clock % 60) // 10 != int(tens)):
                return None
        return _observation(second, f"{roi_info.get('name', 'candidate')}+droite", wide_text, confidence, wide)
    return None


def read_frame_observation(cap, second: float, candidates: list[dict]) -> ScoreboardObservation | None:
    """Lit le bandeau sur l'image à ``second`` (zones candidates de la première passe) ; ``None`` sans lecture utile.

    Les deux premières zones sont lues ; les suivantes ne servent qu'à compléter un bandeau scindé (P1-542)."""
    cap.set(cv2.CAP_PROP_POS_MSEC, float(second) * 1000.0)
    ok, frame = cap.read()
    if not ok or frame is None:
        return None
    best = None
    reads: list[tuple[dict, str, float, dict]] = []
    primary = candidates[:2]
    for roi_idx, roi_info in enumerate(primary):
        rect = tuple(float(roi_info[k]) for k in ("x", "y", "w", "h"))
        text, confidence = ocr_image(_roi(frame, rect))
        parsed = parse_scoreboard_text(text)
        reads.append((roi_info, text, confidence, parsed))
        useful = parsed["clock_seconds"] is not None or parsed["period"] is not None or (parsed["home_score"] is not None)
        if not useful:
            continue
        obs = _observation(second, str(roi_info.get("name", "candidate")), text, confidence, parsed)
        # P2-550 : une lecture AVEC score passe avant une lecture chrono seul (zone qui coupe le bandeau), puis confiance.
        if best is None or (obs.home_score is not None, obs.ocr_confidence) > (best.home_score is not None,
                                                                               best.ocr_confidence):
            best = obs
        if roi_idx == 0 and confidence >= 0.45 and parsed["clock_seconds"] is not None and parsed["home_score"] is not None:
            break
    if best is not None and best.home_score is not None and best.clock_seconds is None:
        widened = _widened_cut_band(second, frame, reads, best)  # P1-2311
        if widened is not None:
            return widened
    if best is None or best.home_score is None:
        split = _split_scoreboard(second, reads, frame, list(candidates[2:]))
        if split is not None:
            return split
        joined = _joined_band(second, reads, frame, list(candidates[2:]))
        if joined is not None:
            return joined
        padded = _padded_small_zone(second, frame, primary)
        if padded is not None:
            return padded
    return best
