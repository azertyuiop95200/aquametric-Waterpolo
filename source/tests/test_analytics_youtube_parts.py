"""Plusieurs liens YouTube par match (P2-15) : parsing, décalages cumulés, localisation."""
from services import youtube_parts as yp


def test_parse_links_orders_dedupes_and_rejects_non_youtube():
    parts, errors = yp.parse_links(
        "https://youtu.be/AAAAAAAAAAA\n\n https://www.youtube.com/watch?v=BBBBBBBBBBB \n"
        "https://youtu.be/AAAAAAAAAAA\nhttps://example.com/x.mp4\n")
    assert [p["video_id"] for p in parts] == ["AAAAAAAAAAA", "BBBBBBBBBBB"]
    assert len(errors) == 2 and "déjà listée" in errors[0] and "n'est pas" in errors[1]
    assert yp.parse_links("   \n")[1] == ["aucun lien YouTube fourni"]


def test_offsets_only_for_parts_with_known_previous_durations():
    parts = [{"video_id": "a", "duration_s": 600}, {"video_id": "b", "duration_s": None},
             {"video_id": "c", "duration_s": 500}]
    assert yp.offsets(parts) == [0.0, 600.0]          # partie 3 : décalage inconnu, rien d'inventé
    parts[1]["duration_s"] = 550.5
    assert yp.offsets(parts) == [0.0, 600.0, 1150.5]


def test_locate_global_instant():
    parts = [{"video_id": "a", "duration_s": 600}, {"video_id": "b", "duration_s": 300}]
    assert yp.locate(parts, 10) == (0, 10)
    assert yp.locate(parts, 650) == (1, 50)
    assert yp.locate(parts, 2000) is None
    assert yp.locate([{"video_id": "a", "duration_s": None}], 10) == (0, 10)


def test_durations_validated_and_kept_when_list_changes():
    assert yp.valid_duration("12.5") == 12.5 and yp.valid_duration(0) is None and yp.valid_duration("x") is None
    old = [{"video_id": "a", "duration_s": 600.0}]
    new, _ = yp.parse_links("https://youtu.be/BBBBBBBBBBB")
    new = [{"url": "u", "video_id": "a", "duration_s": None}] + new
    kept = yp.keep_known_durations(new, old)
    assert kept[0]["duration_s"] == 600.0 and kept[1]["duration_s"] is None
    assert yp.loads(yp.dumps(kept)) == kept and yp.loads("garbage") == []


def test_part_capture_candidates_are_shifted_to_match_timeline_and_stay_candidates():
    from services.youtube_parts import shift_candidates
    rows = shift_candidates([{"second": 30, "event_type": "goal_candidate"}, {"second": "x"}, {"second": -1},
                             {"second": 5, "event_type": "shot_candidate"}], 900.0)
    assert [(r["local_s"], r["global_s"]) for r in rows] == [(5.0, 905.0), (30.0, 930.0)]
    assert all("confirmed" not in r for r in rows)
    assert len(shift_candidates([{"second": i} for i in range(30)], 0, limit=12)) == 12
