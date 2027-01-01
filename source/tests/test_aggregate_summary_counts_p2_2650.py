"""P2-2650 (sonde 705 : lien YouTube en 2 parties capturées) : les compteurs du résumé automatique (interpréteur,
rapport coach, report.json) restaient ceux de la DERNIÈRE capture — « Périodes observées 1 » au-dessus des deux
quarts-temps observés, « Actions candidates 1 » pour 3 candidats listés, « duration_minutes 1.5 » pour 3:00 de vidéos."""
import json
import uuid

from tests.test_agent_import_pipeline import _client

P = 90.0


def _match(client, scales=(2.0, 2.0)):
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis, AutonomousEventCandidate
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                  "video_url": "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB"},
                    follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    for k in (1, 2):
        assert client.post(f"/api/matches/{mid}/youtube/parts/{k}/duration", json={"duration_s": P}).status_code == 200
    with SessionLocal() as db:
        for part, second, kind in ((1, 32.1, "goal_candidate_home"), (2, 41.7, "goal_candidate_away")):
            summary = {"periods_observed": 1, "action_candidates": 1, "goal_candidates": 1, "duration_minutes": 1.5,
                       "capture_duration_minutes": 0.8, "visual_samples": 11, "source_time_offset_seconds": 0.0,
                       "source_time_scale": scales[part - 1]}
            periods = [{"period": part, "start_second": 0.0, "end_second": 89.9, "confidence": "HIGH",
                        "evidence_count": 10}]
            a = AutonomousAnalysis(match_id=mid, engine_version="live-frame-autonomy-v1", observations_json="[]",
                                   summary_json=json.dumps(summary), periods_json=json.dumps(periods))
            db.add(a)
            db.flush()
            db.add(AutonomousEventCandidate(analysis_id=a.id, match_id=mid, second=second, event_type=kind,
                                            confidence_score=.85, confidence_label="MODERATE",
                                            summary=f"Bandeau confirmé, partie {part}.", evidence_json="{}",
                                            source="rapid-autonomy-v1"))
            db.add(MatchCapturePart(match_id=mid, session_id=f"u_m{mid}_{part}{uuid.uuid4().hex[:6]}", part=part,
                                    offset_s=P * (part - 1), autonomous_id=a.id))
            db.commit()
    return mid


def test_compteurs_de_toutes_les_parties():
    client = _client()
    mid = _match(client)
    summary = client.get(f"/matches/{mid}/report.json").json()["auto_summary"]
    assert summary["periods_observed"] == 2
    assert summary["goal_candidates"] == 2
    assert summary["action_candidates"] == 2
    assert summary["duration_minutes"] == 3.0
    assert summary["capture_duration_minutes"] == 1.6
    assert summary["visual_samples"] == 22
    assert "source_time_offset_seconds" not in summary
    assert summary["source_time_scale"] == 2.0
    page = client.get(f"/matches/{mid}/autonomy").text
    assert "<span>Périodes observées</span><b>2</b>" in page
    assert "<span>Actions candidates</span><b>2</b>" in page


def test_vitesses_differentes_non_dites():
    client = _client()
    mid = _match(client, scales=(2.0, 1.0))
    summary = client.get(f"/matches/{mid}/report.json").json()["auto_summary"]
    assert "source_time_scale" not in summary


def test_partie_sans_mesure_pas_de_somme_incomplete():
    from services.reporting import _aggregate_summary_counts
    summary = {"duration_minutes": 1.5}
    automatic = {"periods": [], "summary": {"capture_parts": [{"summary": {"duration_minutes": 1.5}},
                                                              {"summary": {}}]}}
    _aggregate_summary_counts(summary, automatic, 0)
    assert "duration_minutes" not in summary and summary["periods_observed"] == 0


def test_limites_identiques_regroupees_p3_2651():
    """P3-2651 : l'interpréteur répétait chaque limite commune « Partie 1 : … » puis « Partie 2 : … »."""
    from db import SessionLocal
    from models import AutonomousAnalysis
    client = _client()
    mid = _match(client)
    with SessionLocal() as db:
        for a in db.query(AutonomousAnalysis).filter(AutonomousAnalysis.match_id == mid).all():
            a.limitations_json = json.dumps(["Limite commune aux captures.", f"Propre à l'analyse {a.id}."])
        db.commit()
    page = client.get(f"/matches/{mid}/autonomy").text
    assert page.count("Limite commune aux captures.") == 1
    assert "Partie 1 : Limite commune" not in page and "Partie 2 : Propre" in page
