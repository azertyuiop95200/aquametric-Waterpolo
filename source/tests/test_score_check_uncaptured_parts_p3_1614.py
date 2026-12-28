"""P3-1614 : match en plusieurs liens YouTube dont les dernières parties ne sont pas encore capturées (P2-1612). Le
contrôle tableau / codage disait « À la fin de la vidéo … les buts codés après ce moment n'ont pas été filmés (vidéo
arrêtée avant la fin du match) » et « … non filmées (vidéo arrêtée à …) » : faux, ces moments sont dans le lien pas encore
capturé. Le texte parle désormais des captures arrêtées et de la partie à capturer ; vidéo vraiment arrêtée : inchangé."""
from analytics.app_bridge import coded_score_at_video_end, coding_bounded_by_video_end, score_check
from analytics.events import load_events
from tests.test_score_check_missing_after_video_end_p2_1507 import CSV, OCR
from tests.test_score_check_video_end_p2_1484 import _rows

WAIT = {"uncaptured_parts": [3]}


def test_buts_codes_apres_les_captures_pas_encore_vus():
    rows = _rows()
    end = coded_score_at_video_end(rows, {"period": 1, "clock": 450, "second": 29.75, **WAIT})
    assert end["uncaptured_parts"] == [3]
    check = score_check({"A": 4, "B": 2}, {"left": 0, "right": 0, "second": 29.75}, end_score=end)
    msg = check["message"]
    assert check["status"] == "partiel" and check["end_score_match"] is True
    assert ("À la fin des captures du lien (dernier chrono lu au tableau : Q1 7:30, à 29,8 s ; partie 3 du lien pas encore "
            "capturée), le codage donnait 0–0, comme le tableau : les 6 buts codés après ce moment n'ont pas encore été vus, "
            "le score final codé n'est donc pas vérifié par le tableau.") in msg, msg
    assert "filmé" not in msg and "vidéo arrêtée" not in msg
    # Écart à ce moment : buts codés ensuite « pas encore vus ».
    end = coded_score_at_video_end(rows, {"period": 1, "clock": 200, "second": 300, "uncaptured_parts": [3, 4]})
    msg = score_check({"A": 4, "B": 2}, {"left": 1, "right": 0, "second": 300}, end_score=end)["message"]
    assert "parties 3, 4 du lien pas encore capturées" in msg and "n'ont pas encore été vus et n'expliquent pas cet écart" in msg


def test_periodes_non_codees_apres_les_captures_pas_non_filmees():
    rows, _ = load_events(CSV)
    bounded = coding_bounded_by_video_end(rows, {"period": 2, "clock": 421.0, "second": 149.8, **WAIT})
    check = score_check({"A": 1, "B": 0}, OCR, missing_periods=[3, 4], a_side="left", video_end_bounded=bounded)
    msg = check["message"]
    assert check.get("missing_after_video_end")
    assert ("périodes 3, 4 sans événement codé, pas encore mesurées (captures arrêtées à Q2 7:01, à 149,8 s, dernier chrono "
            "lu au tableau ; partie 3 du lien pas encore capturée) : elles n’expliquent pas cet écart. Le codage s'arrête "
            "avec les captures") in msg, msg
    assert "non filmées" not in msg


def test_de_bout_en_bout_page_statistiques():
    import json
    import re
    import uuid
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis
    from tests.test_agent_import_pipeline import _client
    from tests.test_period_read_never_absent_p1_1611 import PART1, PART2
    from tests.test_youtube_capture_then_file_p2_1545 import P
    client = _client()
    links = "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB\nhttps://youtu.be/CCCCCCCCCCC"
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                  "video_url": links}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    assert client.post(f"/api/matches/{mid}/youtube/parts/1/duration", json={"duration_s": 2 * P}).status_code == 200
    with SessionLocal() as db:
        for part, obs, offset in ((1, PART1, 0.0), (2, PART2, 2.0 * P)):
            a = AutonomousAnalysis(match_id=mid, engine_version="live-frame-autonomy-v1", observations_json=json.dumps(obs))
            db.add(a)
            db.flush()
            db.add(MatchCapturePart(match_id=mid, session_id=f"u_m{mid}_{part}{uuid.uuid4().hex[:6]}", part=part,
                                    offset_s=offset, autonomous_id=a.id))
        db.commit()
    csv = ("periode,chrono,equipe,joueur,type,issue\n1,5:00,A,4,tir,but\n3,4:00,B,9,tir,but\n4,5:00,A,7,tir,but\n")
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, follow_redirects=False,
                    files=[("files", ("journal.csv", csv.encode(), "text/csv"))])
    assert r.status_code == 303, r.text
    html = client.get(f"/matches/{mid}/statistiques").text
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S)))
    assert "À la fin des captures du lien" in text and "partie 3 du lien pas encore capturée" in text, text[:3000]
    assert "n'a pas encore été vu" in text or "n&#x27;a pas encore été vu" in html
    assert "vidéo arrêtée avant la fin du match" not in text
