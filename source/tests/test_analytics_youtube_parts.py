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
    # P1-114 : partie sans durée relevée suivie d'autres parties -> instant non placé (pas de mauvais lien)
    assert yp.locate([{"video_id": "a", "duration_s": None}, {"video_id": "b", "duration_s": 300}], 700) is None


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


def test_aggregate_captures_merges_parts_on_match_timeline_without_inventing():
    def vis(duration, samples, windows, lim):
        return {"available": True, "engine": "rapid-v1", "duration_seconds": duration, "sample_count": samples,
                "video_type": "broadcast", "confidence": "medium", "active_seconds": duration / 2,
                "active_windows": windows, "interesting_moments": [], "contact_sheet_file": "",
                "limitations": [lim]}

    def auto(cands, obs=None, reason=None):
        return {"available": True, "engine": "auto-v1", "summary": {"ocr_reason": reason} if reason else {},
                "periods": [{"label": "P1", "start": 5.0, "end": 400.0}], "observations": obs or [],
                "limitations": [], "candidates": cands}

    captures = [
        {"part": 2, "offset_s": 600.0, "vision": vis(500, 40, [{"start": 10, "end": 20}], "flou"),
         "automatic": auto([{"second": 30.0, "event_type": "goal_candidate_left"}],
                           obs=[{"second": 12.0, "home_score": 3, "away_score": 2}])},
        {"part": 1, "offset_s": 0.0, "vision": vis(600, 50, [{"start": 1, "end": 2}], "angle"),
         "automatic": auto([{"second": 100.0, "event_type": "unclassified_action_candidate"}],
                           reason="scoreboard_unreadable")},
    ]
    out = yp.aggregate_captures(captures, total_parts=3)
    v, a = out["vision"], out["automatic"]
    assert out["parts"] == [1, 2] and out["missing_parts"] == [3]
    assert v["duration_seconds"] == 1100 and v["sample_count"] == 90 and v["engine"] == "rapid-v1"
    assert v["active_windows"] == [{"start": 1.0, "end": 2.0, "partie": 1}, {"start": 610.0, "end": 620.0, "partie": 2}]
    assert "Parties non capturées : 3" in v["limitations"][0] and "pas zéro" in v["limitations"][0]
    assert "Partie 1 : angle" in v["limitations"] and "Partie 2 : flou" in v["limitations"]
    assert [(c["second"], c["partie"]) for c in a["candidates"]] == [(100.0, 1), (630.0, 2)]
    assert a["observations"][0]["second"] == 612.0
    assert [p["label"] for p in a["periods"]] == ["Partie 1 · P1", "Partie 2 · P1"]
    assert a["periods"][1]["start"] == 605.0
    # une partie a lu le score : la raison « illisible » d'une autre partie n'est pas reprise globalement
    assert "ocr_reason" not in a["summary"] and len(a["summary"]["capture_parts"]) == 2
    # les entrées ne sont pas modifiées
    assert captures[0]["automatic"]["candidates"][0]["second"] == 30.0


def test_aggregate_captures_single_part_without_vision():
    out = yp.aggregate_captures([{"part": 2, "offset_s": 50.0, "vision": None,
                                  "automatic": {"available": True, "candidates": [{"second": 1.0}],
                                                "summary": {"ocr_reason": "no_frames"}}}], total_parts=2)
    assert out["vision"]["available"] is False and out["vision"]["sample_count"] == 0
    assert out["automatic"]["candidates"][0]["second"] == 51.0
    assert out["automatic"]["summary"]["ocr_reason"] == "no_frames" and out["missing_parts"] == [1]


def test_next_capture_step_chains_parts_without_guessing_start():
    from services.youtube_parts import next_capture_step
    parts = [{"number": 1, "start_s": 0.0, "capture": None}, {"number": 2, "start_s": None, "capture": None}]
    assert next_capture_step(parts) is None  # rien capturé : pas d'enchaînement à proposer
    parts[0]["capture"] = {"analysed": True}
    assert next_capture_step(parts) == {"number": 2, "ready": False}  # début non calé : jamais deviné
    parts[1]["start_s"] = 480.0
    assert next_capture_step(parts) == {"number": 2, "ready": True}
    parts[1]["capture"] = {"analysed": False}
    assert next_capture_step(parts) is None
