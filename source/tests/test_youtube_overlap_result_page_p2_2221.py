"""P2-2221 (sonde 662 `sonde_youtube_capture.py --parties 2 --lien-doublon`) : liens YouTube d'un même match qui se
recouvrent : la page résultat ne disait rien du recouvrement mesuré (seule la page Statistiques le disait, et seulement
avec un codage importé) ; seul le changement de score revu était nommé dans la chronologie."""
import json
import uuid

from services.analysis_diagnostics import youtube_overlaps_note
from tests.test_youtube_parts_overlap_p1_1544 import _readings


def test_note_partial_and_whole():
    part = {"parts": [1, 2], "seconds": 40.0, "junction_second": 90.0, "method": "same_clock", "kind": "youtube"}
    note = youtube_overlaps_note([part])
    assert "Vidéos YouTube qui se recouvrent : la vidéo 2 reprend environ 40 s avant la fin de la vidéo 1" in note
    assert "capturée deux fois" not in note and "ne servent pas aux contrôles du codage" in note
    whole = dict(part, seconds=90.0, method="reversal", from_start=True)
    note = youtube_overlaps_note([whole])
    assert ("reprend environ 1 min 30 s avant la fin de la vidéo 1 (chrono du tableau qui recule à la jonction, dans la "
            "même période ; elle reprend dès le début de la vidéo 1 : même vidéo capturée deux fois ?)") in note
    assert youtube_overlaps_note([]) == "" and youtube_overlaps_note([dict(part, kind="file")]) == ""


def _match_with_parts(client, second_start):
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis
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
        for part, rows, offset in ((1, _readings(0, 90, 4), 0.0), (2, _readings(second_start, 160, 4), 90.0)):
            auto = AutonomousAnalysis(match_id=mid, observations_json=json.dumps(rows))
            db.add(auto)
            db.flush()
            db.add(MatchCapturePart(match_id=mid, session_id=f"u0_m{mid}_{part}{tag}", part=part, offset_s=offset,
                                    autonomous_id=auto.id))
        db.commit()
    return mid


def test_result_page_says_youtube_overlap():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    mid = _match_with_parts(client, 50)  # vidéo 2 : reprend 40 s avant la fin de la vidéo 1
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert "Vidéos YouTube qui se recouvrent : la vidéo 2 reprend environ 40 s avant la fin de la vidéo 1" in page
    mid = _match_with_parts(client, 90)  # vidéos qui se suivent : rien
    assert "Vidéos YouTube qui se recouvrent" not in client.get(f"/matches/{mid}/analysis/result").text
