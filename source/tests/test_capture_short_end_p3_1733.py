"""P3-1733 : capture courte de la DERNIÈRE partie du lien (P2-1731) ou du lien unique recapturé plus court (P2-1732) :
le diagnostic gardait « Vidéo arrêtée avant la fin du match … non filmées » et la page Statistiques « La vidéo s’arrête
avant la fin du match » alors que la suite n'est pas encore mesurée (capture interrompue). Rien n'est compté ni deviné."""
import json
import uuid

from analytics.app_bridge import _uncaptured_txt
from analytics.box_score import _waiting_parts_txt
from services.analysis_diagnostics import mark_shorter_than_earlier_capture, video_end_sentence
from tests.test_team_sheet_only_board_check_result_p3_1630 import _text
from tests.test_youtube_capture_then_file_p2_1545 import P, _half

PART1 = _half(1, 240, (0, 0), (1, 0))                                    # Q1–Q2
PART2 = _half(3, 300, (1, 0), (1, 1))                                    # Q3–Q4
SHORT2 = [r for r in PART2 if r["second"] < 300]                         # partie 2 recapturée 5 min seulement


def test_pur_textes_et_marquage():
    end = {"period": 1, "clock": 190.0, "second": 290.3, "later_periods": [2, 3, 4]}
    assert _uncaptured_txt(end) == "" and _waiting_parts_txt(end) == ""
    diag = {"video_end_unfilmed": dict(end), "message": "Début." + video_end_sentence(end) + " Fin."}
    assert "fin de Q1 et Q2, Q3, Q4 non filmées" in diag["message"]
    mark_shorter_than_earlier_capture(diag, {"earlier_s": 950.3, "latest_s": 290.3})
    assert "Vidéo arrêtée avant la fin du match" not in diag["message"]
    assert ("Dernière capture arrêtée avant la fin du match (dernière lecture du tableau : Q1 3:10, à 290,3 s de la "
            "vidéo) : fin de Q1 et Q2, Q3, Q4 pas encore mesurées (non filmées seulement si la vidéo s’arrête là") in diag["message"]
    marked = diag["video_end_unfilmed"]
    assert _uncaptured_txt(marked) == _waiting_parts_txt(marked) == "dernière capture du lien plus courte qu’une capture précédente"
    # captures en attente (P2-1612) : inchangé
    pending = dict(end, uncaptured_parts=[3])
    diag = {"video_end_unfilmed": pending, "message": "x"}
    mark_shorter_than_earlier_capture(diag, {"earlier_s": 950.3})
    assert "capture_short" not in pending and _uncaptured_txt(pending) == "partie 3 du lien pas encore capturée"


def _client_match(client, captures, links):
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                  "video_url": links}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    if "\n" in links:
        for k in (1, 2):
            assert client.post(f"/api/matches/{mid}/youtube/parts/{k}/duration", json={"duration_s": 2 * P}).status_code == 200
    with SessionLocal() as db:
        for part, obs in captures:
            a = AutonomousAnalysis(match_id=mid, engine_version="live-frame-autonomy-v1", observations_json=json.dumps(obs))
            db.add(a)
            db.flush()
            if part:
                db.add(MatchCapturePart(match_id=mid, session_id=f"u_m{mid}_{part}{uuid.uuid4().hex[:6]}", part=part,
                                        offset_s=2.0 * P * (part - 1), autonomous_id=a.id))
            db.commit()
    page = client.get(f"/matches/{mid}/analysis/result")
    assert page.status_code == 200
    stats = client.get(f"/matches/{mid}/statistiques")
    assert stats.status_code == 200
    return mid, _text(page.text), _text(stats.text)


def test_derniere_partie_courte_pas_encore_mesuree():
    from db import SessionLocal
    from match_stats_routes import _video_diag
    from models import Match
    from tests.test_agent_import_pipeline import _client
    client = _client()
    links = "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB"
    mid, page, stats = _client_match(client, [(1, PART1), (2, PART2), (2, SHORT2)], links)
    assert "Partie 2 du lien capturée seulement sur" in page, page[:6000]
    assert "Vidéo arrêtée avant la fin du match" not in page
    assert "Captures arrêtées avant la fin du match (dernière lecture du tableau : Q3" in page
    # P3-2271 : partie 2 = dernière vidéo du match : passage jusqu'à 32:00 pas encore mesuré, rien au-delà dans les liens
    assert "à 32:00 (fin de la partie 2 du lien, la dernière du match, capturée seulement sur" in page
    assert "pas encore mesuré — recapturer la partie 2 en entier pour mesurer ce passage" in page
    assert "ce qui s’en joue après 32:00 n’est dans aucun lien du match (non filmé)" in page
    assert "La vidéo s’arrête avant la fin du match." not in stats
    assert "Les captures s’arrêtent avant la fin du match (partie 2 du lien capturée seulement sur" in stats
    with SessionLocal() as db:
        assert _video_diag(db, db.get(Match, mid), "video_end_unfilmed") is None


def test_lien_unique_recapture_courte():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    full = PART1
    short = [r for r in PART1 if r["second"] < 300]
    _mid, page, stats = _client_match(client, [(0, full), (0, short)], "https://youtu.be/AAAAAAAAAAA")
    assert "Une capture précédente de ce match allait plus loin" in page, page[:6000]
    assert "Vidéo arrêtée avant la fin du match" not in page
    assert "Dernière capture arrêtée avant la fin du match" in page
    assert "Les captures s’arrêtent avant la fin du match (dernière capture du lien plus courte qu’une capture précédente)." in stats
    # captures dans l'ordre inverse : la dernière est complète jusqu'à Q2 0:10 : phrase historique gardée
    _mid, page, stats = _client_match(client, [(0, short), (0, full)], "https://youtu.be/AAAAAAAAAAA")
    assert "Dernière capture arrêtée" not in page and "Vidéo arrêtée avant la fin du match" in page
    assert "La vidéo s’arrête avant la fin du match." in stats
