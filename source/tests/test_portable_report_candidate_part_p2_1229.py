"""P2-1229 : rapport portable d'un match en plusieurs liens YouTube — la liste « Candidats automatiques » donnait l'instant (chronologie
du match) sans dire de quelle partie venait chaque candidat (la page résultat le disait : « Partie YouTube N »)."""
import json
import re
import uuid

from tests.test_goals_across_video_parts_p1_865 import GOALS, _capture, _rows


def test_portable_report_names_the_part_of_each_candidate():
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
    with SessionLocal() as db:
        for part, start in ((1, 0), (2, 600)):
            capture = _capture(part, float(start), _rows(GOALS, start, start + 600, step=7))["automatic"]
            auto = AutonomousAnalysis(match_id=match_id, observations_json=json.dumps(capture["observations"]))
            db.add(auto)
            db.flush()
            for c in capture["candidates"]:
                db.add(AutonomousEventCandidate(analysis_id=auto.id, match_id=match_id, second=c["second"], event_type=c["event_type"],
                                                confidence_score=c["confidence"], confidence_label=c["confidence_label"],
                                                summary=c["summary"], evidence_json=json.dumps(c["evidence"])))
            db.add(MatchCapturePart(match_id=match_id, session_id=f"p1229-{match_id}-{part}", part=part, offset_s=float(start),
                                    autonomous_id=auto.id))
        db.commit()
    report = client.get(f"/matches/{match_id}/analysis/report.html").text
    section = report.split("<h2>Candidats automatiques</h2>", 1)[1].split("<h2", 1)[0]
    parts = re.findall(r"\(partie YouTube (\d), instant dans la chronologie du match\)", section)
    assert "1" in parts and "2" in parts, section[:1500]
    # Chaque candidat d'une partie est placé après le début de sa partie (instant recalé, pas l'instant de sa vidéo).
    for second, part in re.findall(r"<p>([\d.,]+) s <small class=\"candidate-part\">\(partie YouTube (\d)", section):
        assert float(second.replace(",", ".")) >= (600 if part == "2" else 0)
