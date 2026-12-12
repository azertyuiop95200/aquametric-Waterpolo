from pathlib import Path

import cv2
import numpy as np

from capture_turbo_routes_v7 import _quality_metrics
from capture_turbo_routes_v14 import _final_scan_budget  # ex-V10 fusionnée dans V14 (P3-1 m)
from capture_turbo_routes_v14 import (
    V14_LIVE_OCR_SAMPLES,
    V14_LIVE_VISUAL_SAMPLES,
    V14_MOSAIC_OCR_SAMPLES,
    V14_MOSAIC_VISUAL_SAMPLES,
    V14_VIDEO_OCR_SAMPLES,
    V14_VIDEO_VISUAL_SAMPLES,
)

ROOT = Path(__file__).resolve().parents[1]


def test_quality_detector_distinguishes_blank_from_detailed_mosaic():
    blank = np.zeros((720, 1280, 3), dtype=np.uint8)
    low = _quality_metrics(blank, 4)
    assert low["quality_ok"] is False

    detailed = np.zeros((720, 1280, 3), dtype=np.uint8)
    for x in range(0, 1280, 24):
        cv2.line(detailed, (x, 0), (1279 - x, 719), (255, 255, 255), 2)
    high = _quality_metrics(detailed, 4)
    assert high["quality_ok"] is True
    assert high["quality_score"] > low["quality_score"]


def test_v7_quality_pause_is_time_safe_and_final_rescan_is_bounded():
    source = (ROOT / "capture_turbo_routes_v7.py").read_text(encoding="utf-8")
    # P3-1 (passage 150) : la finalisation V7 (jamais appelée : la route réelle est V16 -> V10) est retirée ; les
    # garanties de finalisation asynchrone sont vérifiées sur V10, qui porte la finalisation réellement servie.
    finalize = (ROOT / "capture_turbo_routes_v14.py").read_text(encoding="utf-8")
    assert "BackgroundTasks" in finalize
    assert '"accepted": True' in finalize
    assert "fast_analysis=True" in finalize
    # Rescan final borné : jamais plus que l'ancien plafond V7 (176 images, 40 lectures OCR), quel que soit le cas.
    for state, span, segments in (({}, 7200, 1), ({}, 1200, 1), ({"progressive_samples": 50}, 3600, 2),
                                  ({"saved_live_frames": 500}, 3600, 4)):
        visual, ocr, _reason = _final_scan_budget(state, 0, span, segments)
        assert 0 < visual <= 176 and 0 < ocr <= 40
    assert "recorder.start(3000)" in source
    assert "enterQualityPause" in source
    assert "recorder.pause()" in source
    assert "activeWallSeconds" in source
    assert "quality_pause_recommended" in source


def test_v8_resolves_post_render_match_urls_prebuffers_and_caps_quality_pauses():
    # La couche V8 est fusionnée dans V7 (P3-1) : mêmes correctifs, même source.
    source = (ROOT / "capture_turbo_routes_v7.py").read_text(encoding="utf-8")
    assert 'html.replace("{{match.id}}", str(match_id))' in source
    assert "setTimeout(r,2800)" in source
    assert "qualityPauseCount>=6" in source


def test_v9_removes_85_plateau_and_uses_normal_async_http_handoff():
    # P3-1 (passage 151) : couche V9 fusionnée dans V10 (même code, même garantie).
    source = (ROOT / "capture_turbo_routes_v14.py").read_text(encoding="utf-8")
    assert "moving = min(87.5, read * 0.884)" in source
    # P3-1 (passage 150) : /finish de V9 (masqué par V10, jamais appelé) retiré ; mêmes garanties sur V10.
    finalize = (ROOT / "capture_turbo_routes_v14.py").read_text(encoding="utf-8")
    # P3-1 (m) : V10 fusionnée dans V14 ; son /finish (passage à 89 %, masqué depuis V13) est retiré. Le /finish
    # réellement servi (ex-V13 dans V14) passe la main en arrière-plan à 91 %, toujours au-dessus du plafond live 87,5 %.
    assert '"analysis_percent": 91.0' in finalize
    assert '"accepted": True' in finalize
    assert "status_code=202" not in finalize and "status_code=202" not in source
    assert "multiple_match_candidates" in finalize


def test_v10_adapts_warmup_and_v16_removes_final_report_wait():
    source = (ROOT / "capture_turbo_routes_v14.py").read_text(encoding="utf-8")
    priority = (ROOT / "priority_analysis_routes.py").read_text(encoding="utf-8")
    assert "warmGood" in source
    assert "setPlaybackRate(1)" in source
    assert "waited<6500" in source
    assert "progressive_samples" in source
    assert "visual_samples=visual_samples" in source
    assert "ocr_samples=ocr_samples" in source
    assert "from capture_turbo_routes_v16 import" in priority
    v14 = (ROOT / "capture_turbo_routes_v14.py").read_text(encoding="utf-8")
    v16 = (ROOT / "capture_turbo_routes_v16.py").read_text(encoding="utf-8")
    assert "def _core_fast_finalize_job(" in v14  # couche V13 fusionnée dans V14 (P3-1 i)
    assert "run_live_frame_analysis" in v14
    assert "report_ready" in v16
    assert "_REPORT_MARKER" in v16
    assert V14_LIVE_VISUAL_SAMPLES == 56
    assert V14_LIVE_OCR_SAMPLES == 4
    assert V14_VIDEO_VISUAL_SAMPLES == 32
    assert V14_VIDEO_OCR_SAMPLES == 4
    assert V14_MOSAIC_VISUAL_SAMPLES == 84
    assert V14_MOSAIC_OCR_SAMPLES == 8

    assert _final_scan_budget({"progressive_samples": 120}, 0, 3600, 4) == (120, 24, "dense live coverage")
    assert _final_scan_budget({"progressive_samples": 50}, 0, 3600, 4) == (132, 28, "live coverage")
    assert _final_scan_budget({}, 0, 1200, 1) == (136, 28, "short capture")
    assert _final_scan_budget({}, 0, 3600, 4) == (144, 32, "fallback verification")


def test_v11_has_independent_post_finish_watchdog_and_history_marker():
    # Couche V11 fusionnée dans V12 (P3-1, passage 209), elle-même fusionnée dans V14 (passage 212).
    source = (ROOT / "capture_turbo_routes_v14.py").read_text(encoding="utf-8")
    extensions = (ROOT / "extensions.py").read_text(encoding="utf-8")
    assert "aquametric-v11-final-watchdog" in source
    assert "response.clone().json()" in source
    assert "payload.accepted" in source
    assert "payload.status_url" in source
    assert "setTimeout(resolve, 600)" in source
    assert "browser_capture_finalize_v11" in source
    assert "background_tasks.add_task(_close_finalize_marker" in source
    assert "app.include_router(video_session_router)" in extensions


def test_fast_browser_normalization_uses_analysis_oriented_fallback():
    source = (ROOT / "services" / "browser_capture_media.py").read_text(encoding="utf-8")
    assert "fast_analysis: bool = False" in source
    assert '"-preset", "ultrafast"' in source
    assert "fps=12" in source
    assert "reencode_h264_fast_analysis" in source
