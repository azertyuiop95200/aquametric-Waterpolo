"""P1-65 : lectures du tableau d'une version antérieure de la vidéo importée mises de côté (module pur)."""
import json

from services.analysis_source import quarantine_stale, source_video_name, stale_message, stamp_summary


def test_source_name_only_for_imported_video():
    assert source_video_name("upload", "/data/uploads/u1_m3.mp4") == "u1_m3.mp4"
    assert source_video_name("upload", "C:\\x\\u1_m3.mp4") == "u1_m3.mp4"
    assert source_video_name("youtube", "") == "" and source_video_name("upload", "") == ""


def test_stamp_never_overwrites():
    stamped = json.loads(stamp_summary('{"goal_candidates": 2}', "a.mp4"))
    assert stamped == {"goal_candidates": 2, "source_video": "a.mp4"}
    assert json.loads(stamp_summary(json.dumps(stamped), "b.mp4"))["source_video"] == "a.mp4"
    assert json.loads(stamp_summary(None, "a.mp4")) == {"source_video": "a.mp4"}
    assert stamp_summary("pas du json", "a.mp4") == "pas du json"


def test_stale_only_when_both_names_known_and_different():
    assert stale_message({"source_video": "a.mp4"}, "upload", "a.mp4") == ""
    assert "version antérieure" in stale_message({"source_video": "a.mp4"}, "upload", "/u/b.mp4")
    assert stale_message({}, "upload", "b.mp4") == ""          # analyse ancienne : rien affirmé
    assert stale_message({"source_video": "a.mp4"}, "youtube", "") == ""


def test_quarantine_keeps_previous_readings_aside():
    obs, periods = [{"second": 1}], [{"period": 1}]
    auto = {"summary": {"source_video": "a.mp4"}, "observations": obs, "periods": periods, "candidates": []}
    quarantine_stale(auto, "upload", "b.mp4")
    assert auto["observations"] == [] and auto["periods"] == []
    assert auto["previous_video"] == {"observations": obs, "periods": periods} and auto["stale_source"]
    fresh = {"summary": {"source_video": "b.mp4"}, "observations": obs, "periods": periods}
    assert quarantine_stale(fresh, "upload", "b.mp4")["observations"] == obs and "stale_source" not in fresh
