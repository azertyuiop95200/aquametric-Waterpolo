"""P1-865 : buts vus à cheval sur deux vidéos YouTube d'un même match. P1-866 : chaque but du score relu est retrouvé ou dit manquant."""
import json
import uuid

import pytest

from services.analysis_diagnostics import analysis_diagnostics, goals_reconciliation
from services.autonomous_engine import infer_candidates
from services.youtube_parts import aggregate_captures


def _rows(goals, start, end, *, step=6, period=None, clock=False, hidden=()):
    """Lectures du tableau de ``start`` à ``end`` (instants de la vidéo de la partie) ; ``goals`` : (instant, côté)."""
    out = []
    for t in range(start + 2, end, step):
        if any(a <= t < b for a, b in hidden):
            continue
        left = sum(1 for g, side in goals if side == "g" and g <= t)
        right = sum(1 for g, side in goals if side == "d" and g <= t)
        out.append({"second": float(t - start), "home_score": left, "away_score": right, "ocr_confidence": .9,
                    "period": period(t) if period else None, "clock_seconds": None, "raw_text": f"ROUEN {left} - {right} NICE"})
    return out


def _capture(part, offset, rows):
    return {"part": part, "offset_s": offset, "vision": None, "automatic": {
        "available": True, "observations": rows, "periods": [], "limitations": [], "summary": {},
        "candidates": [{"id": 1, "second": c.second, "event_type": c.event_type, "confidence": c.confidence,
                        "confidence_label": c.confidence_label, "summary": c.summary, "evidence": c.evidence, "source": "x"}
                       for c in infer_candidates(rows, [])]}}


def _goals(automatic):
    return [c for c in automatic["candidates"] if c["event_type"].startswith(("goal_candidate_", "score_change_window_"))]


GOALS = [(100, "g"), (400, "d"), (598, "g"), (900, "g"), (1150, "d")]


def test_goal_at_the_junction_of_two_videos_is_found():
    captures = [_capture(1, 0.0, _rows(GOALS, 0, 600, step=7)), _capture(2, 600.0, _rows(GOALS, 600, 1200))]
    assert sum(len(_goals(c["automatic"])) for c in captures) == 4  # avant : 4 sur 5, rien pour le but de 598 s
    auto = aggregate_captures(captures, 2)["automatic"]
    goals = _goals(auto)
    assert [g["event_type"][-5:] for g in goals] == ["_home", "_away", "_home", "_home", "_away"]
    for (instant, _side), cand in zip(GOALS, goals):
        assert cand["evidence"]["bracket_start_second"] <= instant <= cand["evidence"]["bracket_end_second"]
    junction = goals[2]
    assert junction["evidence"]["across_parts"] == [1, 2] and junction["partie"] == 2
    assert "fin de la vidéo 1 et le début de la vidéo 2" in junction["summary"]
    assert auto["candidates"] == sorted(auto["candidates"], key=lambda c: c["second"])


def test_one_video_per_period_gives_period_changes_and_buzzer_goal():
    period = lambda t: 1 + t // 600  # noqa: E731
    goals = [(100, "g"), (599, "d"), (1300, "g")]
    captures = [_capture(n + 1, 600.0 * n, _rows(goals, 600 * n, 600 * (n + 1), period=period)) for n in range(4)]
    captures[0]["automatic"]["observations"] = [r for r in captures[0]["automatic"]["observations"] if r["second"] < 596]
    auto = aggregate_captures(captures, 4)["automatic"]
    changes = [(c["evidence"]["before_period"], c["evidence"]["after_period"]) for c in auto["candidates"]
               if c["event_type"] == "period_change_candidate"]
    assert changes == [(1, 2), (2, 3), (3, 4)]
    buzzer = [c for c in _goals(auto) if c["evidence"].get("across_parts")]
    assert len(buzzer) == 1 and buzzer[0]["event_type"] == "score_change_window_away" and buzzer[0]["partie"] == 1
    assert analysis_diagnostics(auto, [])["goals_reconciliation"] == {"total": 3, "located": 3, "missing": 0, "unfilmed": 0, "ranges": []}


def test_nothing_is_invented_between_two_videos():
    same = [_capture(1, 0.0, _rows(GOALS, 0, 590)), _capture(2, 600.0, _rows(GOALS[:2], 600, 1200))]
    assert not [c for c in aggregate_captures(same, 2)["automatic"]["candidates"] if c["evidence"].get("across_parts")]
    # Partie 2 non capturée : le score de la partie 3 n'est pas un but vu, mais le rapport dit ce qui manque.
    hole = [_capture(1, 0.0, _rows(GOALS, 0, 590)), _capture(3, 1000.0, _rows(GOALS, 1000, 1600))]
    auto = aggregate_captures(hole, 3)["automatic"]
    assert not [c for c in auto["candidates"] if c["evidence"].get("across_parts")]
    gap = analysis_diagnostics(auto, [])["goals_reconciliation"]
    assert (gap["total"], gap["located"], gap["missing"]) == (5, 3, 2)
    assert [(r["side"], r["first_goal"], r["last_goal"], r["start_second"], r["end_second"]) for r in gap["ranges"]] == [
        ("left", 2, 3, 584.0, 1002.0)]


def test_goal_already_proposed_by_a_video_is_not_doubled():
    rows = _rows([(100, "g")], 0, 300)
    end = [dict(rows[-1], second=300.0 + k, home_score=2, raw_text="END Q1 ROUEN 2 - 0 NICE") for k in range(3)]
    captures = [_capture(1, 0.0, rows + end), _capture(2, 600.0, _rows([(0, "g"), (0, "g")], 600, 900))]
    assert len(_goals(captures[0]["automatic"])) == 2
    assert len(_goals(aggregate_captures(captures, 2)["automatic"])) == 2


@pytest.mark.parametrize("goals,hidden,start,missing", [
    (GOALS, (), 0, []),
    (GOALS, ((80, 1000),), 0, [("left", 1, 3, 74.0, 1004.0)]),  # tableau masqué : 3 buts d'un coup
    (GOALS, (), 500, [("left", 1, 1, None, 2.0), ("right", 1, 1, None, 2.0)]),  # vidéo commencée à 1–1
])
def test_every_goal_of_the_score_is_located_or_said_missing(goals, hidden, start, missing):
    rows = _rows(goals, start, 1300, hidden=hidden)
    candidates = [{"event_type": c.event_type, "evidence": c.evidence, "second": c.second} for c in infer_candidates(rows, [])]
    out = analysis_diagnostics({"observations": rows, "candidates": candidates}, [])["goals_reconciliation"]
    assert out["total"] == 5 and out["located"] + out["missing"] == 5
    got = [(r["side"], r["first_goal"], r["last_goal"], r["start_second"], r["end_second"]) for r in out["ranges"]]
    for expected in missing:
        assert expected in got
    if not missing:
        assert got == []


def test_no_score_read_means_no_reconciliation():
    assert goals_reconciliation([], [], None) is None


def test_result_page_and_report_show_the_junction_goal_and_the_missing_ones():
    from tests.test_agent_import_pipeline import _client
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis, AutonomousEventCandidate
    client = _client()
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": url}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    client.post(f"/matches/{match_id}/youtube/parts", data={"links": url + "\nhttps://youtu.be/AAAAAAAAAAA\n"})
    goals = [(-5, "d")] + GOALS  # déjà 0–1 au début de la première vidéo
    with SessionLocal() as db:
        for part, start in ((1, 0), (2, 600)):
            capture = _capture(part, float(start), _rows(goals, start, start + 600, step=7))["automatic"]
            auto = AutonomousAnalysis(match_id=match_id, observations_json=json.dumps(capture["observations"]))
            db.add(auto)
            db.flush()
            for c in capture["candidates"]:
                db.add(AutonomousEventCandidate(analysis_id=auto.id, match_id=match_id, second=c["second"], event_type=c["event_type"],
                                                confidence_score=c["confidence"], confidence_label=c["confidence_label"],
                                                summary=c["summary"], evidence_json=json.dumps(c["evidence"])))
            db.add(MatchCapturePart(match_id=match_id, session_id=f"j{match_id}-{part}", part=part, offset_s=float(start),
                                    autonomous_id=auto.id))
        db.commit()
    page = client.get(f"/matches/{match_id}/analysis/result").text
    assert "fin de la vidéo 1 et le début de la vidéo 2" in page
    assert "Buts du dernier score relu : 5 sur 6 ont une fenêtre vidéo à vérifier." in page
    assert "droite du bandeau : but n° 1, déjà au score à la première lecture du tableau (2,0 s)" in page
    report = client.get(f"/matches/{match_id}/analysis/report.html").text
    assert "5 sur 6 ont une fenêtre vidéo" in report and "/video/at" not in report.split('id="goalsReconciliation"')[1].split("</div>")[0]
    assert client.get(f"/matches/{match_id}/analysis/export.zip").status_code == 200
