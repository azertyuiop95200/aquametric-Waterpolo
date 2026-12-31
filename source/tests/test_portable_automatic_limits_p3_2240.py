"""P3-2240 (lacune 663) : le rapport exporté (téléchargement HTML, 01_report/report.html du .zip) ne reprenait que les
limites de la Vision, pas celles de la lecture automatique (dont celles de chaque capture d'un lien YouTube en
plusieurs parties). Le rapport exporté ne reprend pas le message du diagnostic : le recouvrement mesuré y est gardé."""
import json
import uuid

from analysis_result_clean_v2 import _automatic_limits
from tests.test_automatic_limits_result_page_p3_2230 import SPEED
from tests.test_youtube_parts_overlap_p1_1544 import _readings

OVERLAP = "Recouvrement mesuré : la vidéo 2 reprend environ 40 s avant la fin de la vidéo 1."


def test_overlap_kept_only_for_export():
    automatic = {"limitations": [f"Partie 1 : {SPEED}", OVERLAP]}
    assert not any("Recouvrement" in x for x in _automatic_limits(automatic, {}))
    kept = _automatic_limits(automatic, {}, keep_overlap=True)
    assert OVERLAP in kept and len(kept) == 2


def test_portable_report_shows_capture_limits():
    from tests.test_agent_import_pipeline import _client
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                  "video_url": "https://youtu.be/AAAAAAAAAAA"}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    links = "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB\n"
    assert client.post(f"/matches/{mid}/youtube/parts", data={"links": links}, follow_redirects=False).status_code == 303
    for number in (1, 2):
        assert client.post(f"/api/matches/{mid}/youtube/parts/{number}/duration",
                           json={"duration_s": 90 if number == 1 else 110}).status_code == 200
    tag = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        for part, rows, offset in ((1, _readings(0, 90, 4), 0.0), (2, _readings(90, 200, 4), 90.0)):
            auto = AutonomousAnalysis(match_id=mid, observations_json=json.dumps(rows),
                                      limitations_json=json.dumps([SPEED]))
            db.add(auto)
            db.flush()
            db.add(MatchCapturePart(match_id=mid, session_id=f"u0_m{mid}_{part}{tag}", part=part, offset_s=offset,
                                    autonomous_id=auto.id))
        db.commit()
    resp = client.get(f"/matches/{mid}/analysis/report.html")
    assert resp.status_code == 200
    page = resp.text
    assert 'id="automaticLimits"' in page
    block = page.split('id="automaticLimits"')[1].split("</p>")[0]
    assert "Capture lue en vitesse ×2" in block and "Partie 1 :" not in block
