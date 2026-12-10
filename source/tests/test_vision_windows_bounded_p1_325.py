"""P1-325 : fenêtre de jeu probable « 00:00 → 00:20 · 20,8 s » sur une vidéo de 20 s — la dernière image
échantillonnée était prolongée d'une demi-période au-delà de la vidéo. Fenêtres bornées à la durée connue ;
page vision : pourcentages à la française (« 68 % » et non « 68.0 % »)."""
from pathlib import Path

from services.vision_baseline import FrameSignal, _group_windows


def _sig(second, active=0.7):
    return FrameSignal(second=second, pool_ratio=1.0, motion_score=0.0, scene_change=0.0, active_score=active,
                       action_score=0.2)


def test_windows_never_go_past_the_video_end():
    samples = [_sig(1.0 + 2.0 * i) for i in range(10)]  # 1, 3, …, 19 s ; période 2 s ; vidéo de 20 s
    bounded = _group_windows(samples, 2.0, duration=20.0)
    assert bounded == [{"start": 0.0, "end": 20.0, "duration": 20.0, "confidence": 0.7}]
    # Sans durée connue : comportement inchangé (demi-période de part et d'autre).
    assert _group_windows(samples, 2.0)[0]["end"] == 20.0
    assert _group_windows([_sig(1.0), _sig(19.5)], 2.0, duration=20.0)[-1]["end"] == 20.0
    assert _group_windows([_sig(19.5)], 2.0)[0]["end"] == 20.5


def test_all_visual_scans_pass_the_video_duration():
    root = Path(__file__).resolve().parents[1] / "services"
    for name in ("vision_baseline.py", "live_frame_match_analysis.py", "mosaic_match_analysis.py",
                 "report_first_visual.py"):
        text = (root / name).read_text(encoding="utf-8")
        calls = [line for line in text.splitlines() if "_group_windows(signals" in line]
        assert calls and all("duration=" in line for line in calls), name


def test_vision_page_percentages_use_french_decimals():
    html = (Path(__file__).resolve().parents[1] / "templates" / "vision.html").read_text(encoding="utf-8")
    assert "*100)|round(0)}}" not in html
    assert "dec(w.confidence*100, 0)" in html and "dec(m.score*100, 0)" in html
