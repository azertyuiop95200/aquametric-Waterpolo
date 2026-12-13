"""P3-381 : une vidéo figée n'est plus présentée « Extrait court (probable) · Confiance modérée » mais « Vidéo figée »,
confiance faible, avec une limite explicite. Une vidéo animée garde son type habituel."""
from services.rating_labels import video_type_label
from services.vision_baseline import _classify_video_type, scan_local_video
from tests.test_static_video_no_activity_p1_378 import _write


def test_still_video_type(tmp_path):
    video = tmp_path / "static.mp4"
    _write(video, moving=False)
    result = scan_local_video(video, tmp_path / "ev", target_samples=20)
    assert result.video_type == "still_video_candidate"
    assert result.video_type_confidence == "LOW"
    assert any("Aucun mouvement mesurable" in x for x in result.limitations)
    assert video_type_label(result.video_type).startswith("Vidéo figée")


def test_moving_video_keeps_short_clip_type(tmp_path):
    video = tmp_path / "moving.mp4"
    _write(video, moving=True)
    result = scan_local_video(video, tmp_path / "ev", target_samples=20)
    assert result.video_type == "short_clip_candidate"
    assert not any("Aucun mouvement mesurable" in x for x in result.limitations)


def test_classify_without_motion_argument_unchanged():
    assert _classify_video_type(60, 0.0, 30) == ("short_clip_candidate", "MODERATE")
    assert _classify_video_type(3000, 0.0, 1000, avg_motion=0.2) == ("full_match_candidate", "MODERATE")
    assert _classify_video_type(3000, 0.0, 1000, avg_motion=0.0) == ("still_video_candidate", "LOW")
