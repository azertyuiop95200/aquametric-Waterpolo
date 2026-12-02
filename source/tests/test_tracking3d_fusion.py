"""Fusion tracking + Gemini : alignement, appariement, aucun double comptage."""
import numpy as np
import pytest

from tracking3d.fusion import estimate_offset, fuse
from tracking3d.youtube import YouTubeLinkError, normalize_youtube_url, parse_clock, relativize_seconds, segment_body

GEM_OF = {"passe": "pass_complete", "tir": "shot_on_target", "perte/interception": "bad_pass"}


def _scenario(offset=37.5, seed=0):
    rng = np.random.default_rng(seed)
    kinds = ["passe", "passe", "tir", "passe", "perte/interception", "passe", "tir", "passe", "passe",
             "perte/interception", "passe", "tir", "passe", "passe"]
    track, gem = [], []
    t = 12.0
    for k, kind in enumerate(kinds):
        t += rng.uniform(3.5, 9.0)
        team = "A" if (k // 3) % 2 == 0 else "B"
        actor = f"P?{k % 3 + 1}" if team == "A" else f"D{k % 4 + 2}"
        track.append({"type": kind, "t_debut_s": round(t, 2), "equipe": team, "de": actor, "vers": "",
                      "vitesse_kmh": 40 + k, "hauteur_max_m": 1.2, "distance_m": 8.0, "cadre": kind == "tir"})
        if k in (5, 9):          # deux actions vues par le tracking seulement
            continue
        side = "for" if team == "A" else "against"
        cap = {"P?1": 7, "P?2": 4, "P?3": 9}.get(actor)
        gem.append({"second": t + offset + rng.normal(0, 0.35), "event_type": GEM_OF[kind], "side": side,
                    "cap_number": cap, "confidence": 0.9, "counted": True, "evidence": "geste visible"})
    # actions vues par Gemini seulement (non mesurables par le tracking)
    gem.append({"second": 30 + offset, "event_type": "foul", "side": "against", "cap_number": None, "confidence": 0.8,
                "counted": True, "evidence": "faute visible"})
    gem.append({"second": 61 + offset, "event_type": "exclusion_committed", "side": "for", "cap_number": 5,
                "confidence": 0.8, "counted": True, "evidence": "exclusion visible"})
    # observation peu fiable : listée, jamais comptée
    gem.append({"second": 75 + offset, "event_type": "pass_complete", "side": "for", "cap_number": None,
                "confidence": 0.4, "counted": False, "evidence": "passe incertaine"})
    return track, gem


def test_offset_is_estimated_from_common_actions():
    track, gem = _scenario(offset=37.5)
    est = estimate_offset(track, gem)
    assert est["offset"] == pytest.approx(37.5, abs=0.4)
    assert est["matches"] >= 10


def test_offset_can_be_negative_when_file_starts_before_youtube():
    track, gem = _scenario(offset=-8.0, seed=3)
    assert estimate_offset(track, gem)["offset"] == pytest.approx(-8.0, abs=0.4)


def test_fusion_counts_each_real_action_once():
    track, gem = _scenario()
    res = fuse(track, gem, team_names=("Blancs", "Bleus"))
    ev = res["events"]
    assert res["alignment"]["source"] == "estimé"
    assert res["counts"]["fusionnees"] == 12                 # 14 tracking - 2 non vues par Gemini
    assert sum(r["source"] == "both" for r in ev) == 12
    assert sum(r["source"] == "tracking" for r in ev) == 2
    assert sum(r["source"] == "gemini" for r in ev) == 3     # faute, exclusion, passe peu fiable
    counted = [r for r in ev if r["compte"]]
    assert len(counted) == 14 + 2                            # 14 vols réels + faute + exclusion
    tot = res["totals"]
    assert tot["Blancs"]["passes"] + tot["Bleus"]["passes"] == 9
    assert tot["Blancs"]["tirs"] + tot["Bleus"]["tirs"] == 3
    assert tot["Blancs"]["pertes"] + tot["Bleus"]["pertes"] == 2
    # mesures du tracking conservées sur les actions fusionnées, qualification Gemini ajoutée
    both = [r for r in ev if r["source"] == "both"]
    assert all(r["vitesse_kmh"] for r in both) and all(r["t_youtube"] is not None for r in both)


def test_identity_suggested_from_gemini_cap_numbers():
    track, gem = _scenario()
    res = fuse(track, gem, team_names=("Blancs", "Bleus"))
    assert res["identity_suggestions"] == {"P?1": 7, "P?2": 4, "P?3": 9}


def test_contradictory_team_is_not_merged_or_double_counted():
    track = [{"type": "tir", "t_debut_s": 10.0, "equipe": "A", "de": "P5"},
             {"type": "passe", "t_debut_s": 20.0, "equipe": "A", "de": "P5"},
             {"type": "passe", "t_debut_s": 30.0, "equipe": "B", "de": "D3"}]
    gem = [{"second": 10.2, "event_type": "shot_on_target", "side": "against", "confidence": .9, "counted": True},
           {"second": 20.1, "event_type": "pass_complete", "side": "for", "confidence": .9, "counted": True}]
    res = fuse(track, gem, offset=0.0, team_names=("A", "B"))
    shot_rows = [r for r in res["events"] if r["famille"] == "shot"]
    assert len(shot_rows) == 2 and sum(r["compte"] for r in shot_rows) == 1
    assert res["counts"]["conflits"] == 1


def test_interception_side_is_mapped_to_losing_team():
    track = [{"type": "perte/interception", "t_debut_s": 5.0, "equipe": "A", "de": "P2"}]
    gem = [{"second": 5.3, "event_type": "interception", "side": "against", "confidence": .9, "counted": True}]
    res = fuse(track, gem, offset=0.0)
    assert res["counts"]["fusionnees"] == 1


def test_single_source_paths():
    track, gem = _scenario()
    only_t = fuse(track, None)
    assert {r["source"] for r in only_t["events"]} == {"tracking"} and len(only_t["events"]) == 14
    only_g = fuse(None, gem)
    assert {r["source"] for r in only_g["events"]} == {"gemini"}
    assert sum(r["compte"] for r in only_g["events"]) == len(gem) - 1


def test_unreliable_alignment_does_not_merge():
    track = [{"type": "passe", "t_debut_s": 10.0 * k, "equipe": "A"} for k in range(1, 4)]
    gem = [{"second": 500.0 + 13.7 * k, "event_type": "pass_complete", "side": "for", "confidence": .9, "counted": True}
           for k in range(1, 4)]
    res = fuse(track, gem)
    assert res["alignment"]["offset"] is None and res["counts"]["fusionnees"] == 0
    assert len(res["events"]) == 6


def test_youtube_links_and_clock():
    vid = "https://www.youtube.com/watch?v=jEEIEG_NX58"
    for url in ("https://youtu.be/jEEIEG_NX58?si=abc", "youtube.com/watch?v=jEEIEG_NX58&t=30",
                "https://m.youtube.com/watch?v=jEEIEG_NX58", "https://www.youtube.com/live/jEEIEG_NX58",
                "https://www.youtube.com/shorts/jEEIEG_NX58"):
        assert normalize_youtube_url(url) == vid
    for bad in ("", "https://vimeo.com/123", "https://www.youtube.com/watch?v=short", "https://evil.com/youtu.be/jEEIEG_NX58"):
        with pytest.raises(YouTubeLinkError):
            normalize_youtube_url(bad)
    assert parse_clock("1:02:03") == 3723 and parse_clock("62:03") == 3723 and parse_clock("90") == 90
    assert parse_clock("") is None
    with pytest.raises(ValueError):
        parse_clock("1:75")


def test_segment_body_and_time_relativization():
    body = segment_body("m", "https://www.youtube.com/watch?v=jEEIEG_NX58", 118.0, 182.0, "p", {"type": "object"})
    v = body["input"][0]
    assert v["type"] == "video" and v["uri"].endswith("jEEIEG_NX58") and "data" not in v
    assert v["processing"] == {"type": "static", "fps": 4, "start_offset": 118.0, "end_offset": 182.0}
    assert body["store"] is False
    assert segment_body("m", "u", 1, 2, "p", {}, offsets_as_strings=True)["input"][0]["processing"]["start_offset"] == "1.000s"
    absolute = {"actions": [{"second": 130.0}, {"second": 175.5}]}
    assert [a["second"] for a in relativize_seconds(absolute, 118, 182)["actions"]] == [12.0, 57.5]
    relative = {"actions": [{"second": 12.0}]}
    assert relativize_seconds(relative, 118, 182)["actions"][0]["second"] == 12.0
