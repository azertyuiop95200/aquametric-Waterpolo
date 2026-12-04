"""Ajout de parties à une vidéo déjà importée (agent P2-62) : manifeste fusionné sans ffmpeg."""
from services.video_parts import merge_appended_rows


def test_appended_parts_follow_existing_single_video():
    appended = {"parts": [{"index": 1, "name": "u1_t1_x.mp4", "duration": 900.0, "offset": 0.0},
                          {"index": 2, "name": "Q3.mp4", "duration": 480.0, "offset": 900.0}]}
    rows = merge_appended_rows(None, "Q1-Q2.mp4", appended)
    assert [(r["index"], r["name"], r["offset"]) for r in rows] == [(1, "Q1-Q2.mp4", 0.0), (2, "Q3.mp4", 900.0)]


def test_appended_parts_keep_original_parts_of_an_assembled_video():
    previous = {"parts": [{"index": 1, "name": "Q1.mp4", "duration": 500.0, "offset": 0.0},
                          {"index": 2, "name": "Q2.mp4", "duration": 520.0, "offset": 500.0}]}
    appended = {"parts": [{"index": 1, "name": "m_parts.mp4", "duration": 1020.0, "offset": 0.0},
                          {"index": 2, "name": "Q3.mp4", "duration": 480.0, "offset": 1020.0},
                          {"index": 3, "name": "Q4.mp4", "duration": 490.0, "offset": 1500.0}]}
    rows = merge_appended_rows(previous, "m_parts.mp4", appended)
    assert [(r["index"], r["name"], r["offset"]) for r in rows] == [
        (1, "Q1.mp4", 0.0), (2, "Q2.mp4", 500.0), (3, "Q3.mp4", 1020.0), (4, "Q4.mp4", 1500.0)]
    assert previous["parts"][0]["index"] == 1  # l'ancien manifeste n'est pas modifié
