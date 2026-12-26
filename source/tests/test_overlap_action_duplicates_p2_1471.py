"""P2-1471 : fichiers vidéo importés qui se recouvrent (P2-1470) : le passage revu au début du fichier 2 est analysé deux fois
par l'analyse des actions ; une même action y était comptée deux fois dans les statistiques automatiques.

Sonde du passage 548 : vidéo assemblée Q1a.mp4 (600 s) + Q1b.mp4 qui reprend 40 s avant la fin de Q1a. Un tir de l'équipe
(bonnet 7) vu à 580 s dans Q1a est revu à 620 s dans Q1b : compté 2 fois avant ce correctif."""
from services.video_action_schema import ActionObservation
from services.unified_timeline import unified_timeline
from services.video_action_report import _fill_totals, mark_overlap_repeats

OVERLAP = [{"parts": [1, 2], "names": ["Q1a.mp4", "Q1b.mp4"], "seconds": 40.0, "junction_second": 600.0}]


def _a(second, event_type="shot_on_target", side="for", cap=7, key=None, seg=0, conf=.9):
    row = ActionObservation(second=second, event_type=event_type, side=side, cap_number=cap, confidence=conf,
                            evidence="Fixture synthétique.", identity_evidence="Fixture : bonnet visible.",
                            team_evidence="Fixture : équipe vue au bandeau.").model_dump()
    return {**row, "counted": conf >= .65, "segment_index": seg, "key": key or f"k{second}{event_type}{side}",
            "label": event_type, "identity": f"Bonnet {cap}" if cap else "Bonnet indéterminé"}


def _report(rows):
    report = {"events": [], "players": []}
    _fill_totals(report, rows)
    return report


def test_action_revue_dans_le_recouvrement_comptee_une_fois():
    rows = [_a(300), _a(580, key="first"), _a(620.8, seg=9),           # même tir vu 2 fois (580 ↔ 620,8 − 40)
            _a(590, "pass_complete", "against", None), _a(631.5, "pass_complete", "against", 4, seg=9),  # bonnet lu une fois
            _a(625, "goal", "against", 3, seg=9),                       # but sans jumelle : gardé, signalé
            _a(700, seg=10)]                                            # hors du passage revu
    report = _report(rows)
    assert report["event_count"] == 7
    assert report["team"]["basic"] == _report([_a(300), _a(580), _a(620.8), _a(700)])["team"]["basic"]
    assert mark_overlap_repeats(report, OVERLAP) == 2
    assert report["event_count"] == 5 and report["excluded_count"] == 2 and report["overlap_duplicates"] == 2
    assert report["team"]["basic"] == _report([_a(300), _a(580), _a(700)])["team"]["basic"]
    dup = next(r for r in rows if r["second"] == 620.8)
    assert not dup["counted"] and dup["overlap_twin_key"] == "first"
    assert "Doublon probable" in dup["overlap_note"] and "09:40" in dup["overlap_note"] and "fichier 1" in dup["overlap_note"]
    goal = next(r for r in rows if r["event_type"] == "goal")
    assert goal["counted"] and goal["overlap_repeat"] and "à vérifier" in goal["overlap_note"]
    assert all(r["counted"] for r in rows if r["second"] in (300, 580, 590, 700))
    timeline = unified_timeline(video_actions=rows)["rows"]
    details = {r["second"]: r["detail"] for r in timeline}
    assert "doublon probable" in details[620.8] and "passage filmé deux fois, à vérifier" in details[625]


def test_rien_sans_recouvrement_ni_pour_une_autre_equipe_ou_un_autre_bonnet():
    rows = [_a(580), _a(620, side="against"), _a(621, cap=9)]
    report = _report(rows)
    assert mark_overlap_repeats(report, []) == 0 and report["event_count"] == 3
    assert mark_overlap_repeats(report, OVERLAP) == 0 and report["event_count"] == 3
    assert all("overlap_twin_key" not in r for r in rows)
    stale = _report([_a(580), _a(620)])
    stale["stale_source"] = "vidéo antérieure"
    assert mark_overlap_repeats(stale, OVERLAP) == 0 and stale["event_count"] == 2


def test_branche_dans_l_instantane_de_la_page_resultat():
    from services import analysis_product
    rows = [_a(580, key="first"), _a(620.5, seg=9)]
    snapshot = {"diagnostics": {"uploaded_overlaps": OVERLAP}, "video_actions": _report(rows)}
    analysis_product._mark_overlap_actions(snapshot)
    assert snapshot["video_actions"]["event_count"] == 1 and snapshot["video_actions"]["overlap_duplicates"] == 1
    plain = {"diagnostics": {}, "video_actions": _report([_a(580), _a(620.5, seg=9)])}
    analysis_product._mark_overlap_actions(plain)
    assert plain["video_actions"]["event_count"] == 2
