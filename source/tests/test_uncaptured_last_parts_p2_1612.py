"""P2-1612 : match en 3 liens YouTube (Q1–Q2, Q3, Q4) ; parties 1 et 2 capturées, partie 3 pas encore (sa durée de la
partie 2 jamais relevée : début non calé). Le rapport disait « Vidéo arrêtée avant la fin du match … fin de Q3 et Q4 non
filmées » : faux, Q4 est dans le lien 3, simplement pas encore capturé (non mesuré, pas « non filmé »)."""
import json
import re
import uuid

from services.analysis_diagnostics import analysis_diagnostics
from services.youtube_parts import aggregate_captures
from tests.test_period_read_never_absent_p1_1611 import PART1, PART2
from tests.test_youtube_capture_then_file_p2_1545 import P


def _agg(total):
    return aggregate_captures([{"part": 1, "offset_s": 0, "automatic": {"available": True, "observations": PART1}},
                               {"part": 2, "offset_s": 2 * P, "automatic": {"available": True, "observations": PART2}}], total)


def test_message_dit_partie_non_capturee_pas_non_filmee():
    diag = analysis_diagnostics(_agg(3)["automatic"], [], uncaptured_after={"last_captured": 2, "parts": [3]})
    assert "non filmée" not in diag["message"] and "Vidéo arrêtée" not in diag["message"]
    assert ("Captures arrêtées à la partie 2 du lien (dernière lecture du tableau : Q3 0:10, à 1430,3 s de la chronologie "
            "du match) : fin de Q3 et Q4 pas encore mesurées — partie 3 du lien pas encore capturée") in diag["message"]
    assert diag["video_end_unfilmed"]["uncaptured_parts"] == [3]
    # Toutes les parties capturées : la vidéo s'arrête vraiment là, message inchangé.
    full = analysis_diagnostics(_agg(2)["automatic"], [])
    assert "Vidéo arrêtée avant la fin du match" in full["message"] and "fin de Q3 et Q4 non filmées" in full["message"]


def _text(html):
    html = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_de_bout_en_bout_page_resultat_et_statistiques():
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis, Match
    from match_stats_routes import _video_diag
    from tests.test_agent_import_pipeline import _client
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
    page = _text(client.get(f"/matches/{mid}/analysis/result").text)
    assert "Captures arrêtées à la partie 2 du lien" in page and "partie 3 du lien pas encore capturée" in page
    assert "fin de Q3 et Q4 non filmées" not in page
    assert "Période Q1 absente" not in page  # P1-1611
    stats = client.get(f"/matches/{mid}/statistiques")
    assert stats.status_code == 200
    assert "Les captures s’arrêtent avant la fin du match (partie 3 du lien pas encore capturée)." in _text(stats.text)
    with SessionLocal() as db:
        assert _video_diag(db, db.get(Match, mid), "video_end_unfilmed") is None  # codage de Q4 (lien 3) jamais « non filmé »
