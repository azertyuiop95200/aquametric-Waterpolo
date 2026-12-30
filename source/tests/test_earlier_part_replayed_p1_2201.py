"""P1-2201 (sonde 660 `sonde_deux_fichiers.py --duree 8:00 --doublon video-reenc --chevauchement`) : 3 fichiers, le 3ᵉ
(« Q1 copie.mp4 ») remontre le 1er (Partie1 : P1 3:00 → 1:30), après Partie2 (P1 1:50 → 0:20). Le recouvrement n'était
mesuré qu'avec le fichier JUSTE AVANT : rien n'était dit, le score revu (1–0 après 1–1) devenait le « dernier score relu »
(« codage au-dessus du tableau : but en trop ») et un but « absent du codage » coupait le déroulé."""
from analytics.scoreboard_clock import _unrefilmed
from services.analysis_diagnostics import mark_refilmed_observations, overlaps_note, uploaded_parts_overlaps
from services.video_action_report import mark_overlap_repeats

PARTS = [{"index": 1, "name": "Partie1.mp4", "offset": 0.0, "duration": 90.0},
         {"index": 2, "name": "Partie2.mp4", "offset": 90.0, "duration": 90.0},
         {"index": 3, "name": "Q1 copie.mp4", "offset": 180.0, "duration": 90.0}]


def _obs(second, clock, score):
    return {"second": second, "period": 1, "clock_seconds": clock, "home_score": score[0], "away_score": score[1]}


def _file1(offset=0.0):
    # Partie1 : P1 3:00 → 1:30, but de Granville à 75 s (chrono 1:45)
    return [_obs(offset + t, 180 - round(t), (1, 0) if t >= 75 else (0, 0)) for t in (0, 12.8, 25.7, 38.5, 51.4, 64.2,
                                                                                   70.6, 73.9, 77.1, 89.9)]


def _observations():
    file2 = [_obs(90 + t, 110 - round(t), (1, 1) if t >= 50 else (1, 0)) for t in (3.2, 16, 28.9, 41.7, 54.6, 67.4, 80.3,
                                                                                89.8)]
    return _file1() + file2 + _file1(180.0)


def test_third_file_replaying_first_is_measured_and_said():
    laps = uploaded_parts_overlaps(_observations(), PARTS)
    earlier = [o for o in laps if o.get("method") == "earlier"]
    assert len(earlier) == 1
    o = earlier[0]
    assert o["parts"] == [1, 3] and o["names"] == ["Partie1.mp4", "Q1 copie.mp4"] and o["junction_second"] == 180.0
    assert o["seconds"] == 90.0 and abs(o["shift"] - 180.0) <= 1.5
    note = overlaps_note(earlier)
    assert "le fichier 3 (Q1 copie.mp4) remontre un passage déjà filmé dans le fichier 1 (Partie1.mp4)" in note
    marked = mark_refilmed_observations(_observations(), laps)
    assert all(r.get("is_replay") for r in marked if r["second"] >= 180)
    assert not any(r.get("is_replay") for r in marked if r["second"] < 90)


def test_coded_instant_in_replay_mapped_with_measured_shift():
    marked = mark_refilmed_observations(_observations(), uploaded_parts_overlaps(_observations(), PARTS))
    assert abs(_unrefilmed(255.0, marked, {}) - 75.0) <= 1.5  # pas 255 − 90 (longueur de la fenêtre)


def test_repeat_twin_found_in_the_earlier_file():
    from services.video_action_schema import ActionObservation
    from services.video_action_report import _fill_totals

    def _a(second, key):
        row = ActionObservation(second=second, event_type="shot_on_target", side="for", cap_number=7, confidence=.9,
                                evidence="Fixture synthétique.", identity_evidence="Fixture : bonnet visible.",
                                team_evidence="Fixture : équipe vue au bandeau.").model_dump()
        return {**row, "counted": True, "segment_index": 0, "key": key, "label": "shot_on_target", "identity": "Bonnet 7"}
    laps = [o for o in uploaded_parts_overlaps(_observations(), PARTS) if o.get("method") == "earlier"]
    rows = [_a(40.0, "first"), _a(130.0, "middle"), _a(220.5, "again")]
    report = {"events": [], "players": []}
    _fill_totals(report, rows)
    assert mark_overlap_repeats(report, laps) == 1
    again = next(r for r in rows if r["key"] == "again")
    assert not again["counted"] and again["overlap_twin_key"] == "first" and "fichier 1" in again["overlap_note"]
    assert all(r["counted"] for r in rows if r["key"] != "again")


def test_no_earlier_replay_when_clock_never_seen_before():
    obs = _observations()
    shifted = [dict(r, clock_seconds=r["clock_seconds"] + 400) if r["second"] >= 180 else r for r in obs]
    assert not [o for o in uploaded_parts_overlaps(shifted, PARTS) if o.get("method") == "earlier"]
