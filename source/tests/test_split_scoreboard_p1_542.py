"""P1-542 : bandeau scindé — score des deux équipes en haut à gauche (souvent sur deux lignes, sans chrono) et période +
chrono en haut à droite. Aucune zone ne contenait les deux, seules les deux premières zones étaient lues : « 0 lecture du
score » sur une vidéo au tableau parfaitement net (sonde réelle de bout en bout du passage 314).
P1-543 : « QT 3:22 » / « Q 3:22 » (Q1 mal lu) donnait la période 3 (chiffre des minutes du chrono)."""
import cv2
import numpy as np
import pytest

import services.scoreboard_ocr as ocr

TOP_LEFT = {"name": "top_left", "x": 0.0, "y": 0.0, "w": 0.42, "h": 0.2}
TOP_WIDE = {"name": "top_wide", "x": 0.0, "y": 0.0, "w": 0.72, "h": 0.2}
TOP_RIGHT = {"name": "top_right", "x": 0.58, "y": 0.0, "w": 0.42, "h": 0.2}
BOTTOM_RIGHT = {"name": "bottom_right", "x": 0.58, "y": 0.8, "w": 0.42, "h": 0.2}


class _Cap:
    def set(self, *_):
        return True

    def read(self):
        return True, np.zeros((72, 128, 3), dtype=np.uint8)


def _fake_ocr(monkeypatch, texts: dict, calls: list | None = None):
    monkeypatch.setattr(ocr, "_roi", lambda frame, rect: rect)

    def fake(rect):
        if calls is not None:
            calls.append(rect)
        return texts.get(rect, ("", 0.0))

    monkeypatch.setattr(ocr, "ocr_image", fake)


def _rect(roi):
    return tuple(float(roi[k]) for k in ("x", "y", "w", "h"))


def test_score_left_and_clock_right_are_assembled(monkeypatch):
    _fake_ocr(monkeypatch, {
        _rect(TOP_LEFT): ("CNM 2 GWP 1", 0.86),
        _rect(TOP_WIDE): ("CNM_ 2)", 0.72),
        _rect(TOP_RIGHT): ("Q1 6:00", 0.70),
    })
    obs = ocr.read_frame_observation(_Cap(), 120.0, [TOP_LEFT, TOP_WIDE, TOP_RIGHT])
    assert obs is not None
    assert (obs.home_score, obs.away_score, obs.period, obs.clock_seconds) == (2, 1, 1, 360)
    assert obs.roi_name == "top_left+top_right"
    assert "CNM 2 GWP 1" in obs.raw_text and "Q1 6:00" in obs.raw_text
    assert 0.70 <= obs.ocr_confidence <= 0.86


def test_parts_are_parsed_separately_never_glued_into_a_period(monkeypatch):
    # Concaténés, « GWP 2 » + « QT 9:35 » donnaient « 2 QT » = période 2 et le score disparaissait.
    _fake_ocr(monkeypatch, {
        _rect(TOP_LEFT): ("CNM 2 GWP 2", 0.86),
        _rect(TOP_WIDE): ("", 0.0),
        _rect(TOP_RIGHT): ("QT 9:35", 0.72),
    })
    obs = ocr.read_frame_observation(_Cap(), 144.2, [TOP_LEFT, TOP_WIDE, TOP_RIGHT])
    assert obs is not None and (obs.home_score, obs.away_score) == (2, 2)
    assert obs.period is None and obs.clock_seconds == 575


def test_clock_first_zone_still_completed_by_score_zone(monkeypatch):
    _fake_ocr(monkeypatch, {
        _rect(TOP_RIGHT): ("Q2 5:10", 0.9),
        _rect(TOP_LEFT): ("CNM 4 GWP 3", 0.8),
    })
    obs = ocr.read_frame_observation(_Cap(), 10.0, [TOP_RIGHT, TOP_LEFT])
    assert obs is not None and (obs.home_score, obs.away_score, obs.period, obs.clock_seconds) == (4, 3, 2, 310)


def test_no_assembly_across_opposite_edges(monkeypatch):
    _fake_ocr(monkeypatch, {
        _rect(TOP_LEFT): ("CNM 2 GWP 1", 0.86),
        _rect(TOP_WIDE): ("", 0.0),
        _rect(BOTTOM_RIGHT): ("Q1 6:00", 0.70),
    })
    obs = ocr.read_frame_observation(_Cap(), 1.0, [TOP_LEFT, TOP_WIDE, BOTTOM_RIGHT])
    assert obs is None or obs.home_score is None


def test_ambiguous_score_part_is_never_guessed(monkeypatch):
    # Trois nombres (score + chrono des tirs non étiqueté ?) : aucun score deviné.
    _fake_ocr(monkeypatch, {
        _rect(TOP_LEFT): ("CNM 2 GWP 1 23", 0.86),
        _rect(TOP_WIDE): ("", 0.0),
        _rect(TOP_RIGHT): ("Q1 6:00", 0.70),
    })
    obs = ocr.read_frame_observation(_Cap(), 1.0, [TOP_LEFT, TOP_WIDE, TOP_RIGHT])
    assert obs is None or obs.home_score is None


def test_third_zone_not_read_when_a_zone_gives_the_full_scoreboard(monkeypatch):
    calls = []
    _fake_ocr(monkeypatch, {_rect(TOP_WIDE): ("CNM 2 GWP 1 Q1 6:00", 0.9)}, calls)
    obs = ocr.read_frame_observation(_Cap(), 1.0, [TOP_WIDE, TOP_LEFT, TOP_RIGHT])
    assert obs is not None and (obs.home_score, obs.away_score) == (2, 1)
    assert _rect(TOP_RIGHT) not in calls and len(calls) == 1


@pytest.mark.parametrize("text, period", [
    ("QT 3:22", None), ("Q 3:22", None), ("P 2:15", None), ("Q3 3:22", 3), ("QUARTER 3 4:00", 3),
    ("QT 2 5:10 3 4", 2), ("PERIOD 2 3 2", 2),
])
def test_clock_minutes_never_read_as_period_p1_543(text, period):
    assert ocr.parse_scoreboard_text(text)["period"] == period


def _frame(home: int, away: int, clock: str) -> np.ndarray:
    img = np.full((360, 640, 3), (168, 95, 31), dtype=np.uint8)
    cv2.rectangle(img, (14, 6), (120, 62), (0, 0, 0), -1)
    cv2.putText(img, f"CNM {home}", (18, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (255, 255, 255), 2)
    cv2.putText(img, f"GWP {away}", (18, 56), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (255, 255, 255), 2)
    cv2.rectangle(img, (480, 10), (630, 48), (0, 0, 0), -1)
    cv2.putText(img, f"Q1 {clock}", (488, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 255), 2)
    return img


@pytest.mark.skipif(not ocr.tesseract_available(), reason="Tesseract absent")
def test_real_split_scoreboard_video_is_read(tmp_path, monkeypatch):
    """Vidéo réelle (OpenCV) : score à gauche sur deux lignes, période + chrono à droite. Avant : 0 lecture."""
    monkeypatch.setenv("AQUAMETRIC_OCR_BACKEND", "auto")
    path = tmp_path / "split.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 2, (640, 360))
    for i in range(16):
        home = 1 if i >= 8 else 0
        remaining = 420 - i
        writer.write(_frame(home, 0, f"{remaining // 60}:{remaining % 60:02d}"))
    writer.release()
    rois = [TOP_LEFT, TOP_WIDE, TOP_RIGHT]
    obs = ocr.sample_scoreboard_observations(path, rois, 8.0, max_samples=8)
    scored = [o for o in obs if o.home_score is not None]
    assert scored, [o.raw_text for o in obs]
    assert all((o.home_score, o.away_score) in {(0, 0), (1, 0)} for o in scored), [o.raw_text for o in scored]
    assert all(o.clock_seconds is not None and 400 <= o.clock_seconds <= 420 for o in scored)
