"""P1-218 : une action Gemini non comptée (confiance insuffisante) ne confirme jamais une action du tracking."""
from tracking3d.fusion import fuse


def test_low_confidence_goal_does_not_turn_tracking_shot_into_goal():
    track = [{"type": "tir", "t_debut_s": 10.0, "equipe": "A", "de": "P?1", "vers": "", "cadre": True}]
    gem = [{"second": 10.3, "event_type": "goal", "side": "for", "cap_number": 7, "confidence": 0.4,
            "counted": False, "evidence": "but incertain"}]
    res = fuse(track, gem, offset=0.0, team_names=("Blancs", "Bleus"))
    tot = res["totals"]["Blancs"]
    assert tot["tirs"] == 1 and tot["buts"] == 0 and tot["confirmees_par_les_deux"] == 0
    assert res["counts"]["fusionnees"] == 0
    shot = next(r for r in res["events"] if r["source"] == "tracking")
    assert not shot.get("but") and shot["bonnet_gemini"] is None
    unc = next(r for r in res["events"] if r["source"] == "gemini")
    assert unc["compte"] is False


def test_counted_goal_still_confirms_tracking_shot():
    track = [{"type": "tir", "t_debut_s": 10.0, "equipe": "A", "de": "P?1", "vers": "", "cadre": True}]
    gem = [{"second": 10.3, "event_type": "goal", "side": "for", "cap_number": 7, "confidence": 0.9,
            "counted": True, "evidence": "but visible"}]
    res = fuse(track, gem, offset=0.0, team_names=("Blancs", "Bleus"))
    tot = res["totals"]["Blancs"]
    assert tot["buts"] == 1 and tot["confirmees_par_les_deux"] == 1 and len(res["events"]) == 1
