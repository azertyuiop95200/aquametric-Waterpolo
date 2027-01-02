"""P2-2701 (lacune 709) : chronologie unifiée — but codé et but candidat du bandeau au même moment listés séparément sans un mot :
les deux lignes restent séparées (jamais fusionnées ni comptées de plus) mais chacune dit « même but probable » que l'autre."""
from services.unified_timeline import unified_timeline

NAMES = {"A": "Granville", "B": "Lille"}


def _goal(video_s, team="A", chrono="05:10"):
    return {"periode": 1, "chrono": chrono, "equipe": team, "joueur": 7, "type": "tir", "issue": "but", "video_s": video_s}


def _cand(second, lo, hi, team=""):
    return {"second": second, "event_type": "goal_candidate_home", "confidence_label": "HIGH", "summary": "Bandeau 0-0 → 1-0",
            "side_team": team, "evidence": {"bracket_start_second": lo, "bracket_end_second": hi}}


def test_one_to_one_pair_named_on_both_lines():
    t = unified_timeline(coded=[_goal(40.0)], candidates=[_cand(50.0, 45.0, 50.0, "Granville")], names=NAMES)
    assert t["total"] == 2 and t["counts"]["codé"] == 1 and t["counts"]["candidat à vérifier"] == 1
    coded = next(r for r in t["rows"] if r["source"] == "codé")
    cand = next(r for r in t["rows"] if r["source"] != "codé")
    assert "même but probable que le but codé de Granville (P1 05:10, 0:40 de vidéo) : lignes gardées séparées, à confirmer" \
        in cand["detail"]
    assert "changement de score lu au bandeau entre 0:45 et 0:50 de vidéo : même but probable, à confirmer" in coded["detail"]
    assert not any(k.startswith("_goal") for r in t["rows"] for k in r)


def test_nothing_when_far_other_team_or_ambiguous():
    far = unified_timeline(coded=[_goal(10.0)], candidates=[_cand(50.0, 45.0, 50.0)], names=NAMES)
    other = unified_timeline(coded=[_goal(48.0, team="B")], candidates=[_cand(50.0, 45.0, 50.0, "Granville")], names=NAMES)
    two = unified_timeline(coded=[_goal(40.0), _goal(55.0, chrono="04:55")], candidates=[_cand(50.0, 45.0, 50.0)], names=NAMES)
    for t in (far, other, two):
        assert not any("même but probable" in (r["detail"] or "") for r in t["rows"])


def test_goal_placed_by_board_clock_also_paired():
    """Capture d'un lien : but codé sans instant vidéo, situé d'après le chrono lu au tableau (P2-1479)."""
    readings = [(float(s), 1, 345.0 - s) for s in range(0, 80, 2)]  # (instant vidéo, période, chrono restant)
    g = _goal(None)
    t = unified_timeline(coded=[g], candidates=[_cand(50.0, 45.0, 50.0)], names=NAMES, board_readings=readings)
    cand = next(r for r in t["rows"] if r["source"] != "codé")
    coded = next(r for r in t["rows"] if r["source"] == "codé")
    assert "situé d'après le chrono lu" in coded["detail"]
    assert "même but probable que le but codé de Granville (P1 05:10, situé vers 0:34 de vidéo d'après son chrono)" in cand["detail"]
