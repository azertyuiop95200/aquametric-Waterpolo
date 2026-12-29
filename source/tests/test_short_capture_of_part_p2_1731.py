"""P2-1731 : match en plusieurs liens YouTube dont la DERNIÈRE capture d'une partie (la seule agrégée) s'arrête bien avant
la fin de la partie (recapture interrompue, sonde 613 `sonde_youtube_capture.py --parties 2 --recapture courte-apres`) :
la fin de la partie n'était dite nulle part (aucun changement de période lu à travers ce passage) et la capture précédente,
complète, était écartée sans un mot. Désormais dit (« pas encore mesuré »), rien n'est compté ni deviné."""
import json
import uuid

from services.analysis_diagnostics import short_captured_parts
from tests.test_team_sheet_only_board_check_result_p3_1630 import _text
from tests.test_youtube_capture_then_file_p2_1545 import P, _half

PART1 = _half(1, 240, (0, 0), (1, 0))            # Q1–Q2, but de Granville à 240 s
SHORT1 = [r for r in PART1 if r["second"] < 300]  # recapture arrêtée à 5 min
PART2 = _half(3, 300, (1, 0), (1, 1))            # Q3–Q4, but de Lille


def test_pur_sans_duree_ou_capture_complete_rien():
    assert short_captured_parts(PART1, []) == []
    assert short_captured_parts(PART1, None) == []
    out = short_captured_parts(SHORT1 + [dict(r, second=r["second"] + 2 * P) for r in PART2],
                               [{"part": 1, "offset_s": 0.0, "captured_s": 290.3, "duration_s": 2.0 * P,
                                 "earlier_longer_s": None}])
    assert len(out) == 1
    label = out[0]["label"]
    assert label.startswith("Partie 1 du lien capturée seulement sur 4:50 (durée de la partie : 16:00")
    assert "de 4:50 à 16:00 de la chronologie du match, pas encore mesuré" in label
    assert "dernière lecture du tableau dans cette partie : Q1 3:10, score 1–0 à 290,3 s" in label
    assert "lecture suivante : Q3 8:00, score 1–0 à 960,3 s" in label
    assert "Score lu inchangé (1–0) avant et après." in label
    assert "capture précédente" not in label


def _match(client, captures):
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis
    links = "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB"
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                  "video_url": links}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    for k in (1, 2):
        assert client.post(f"/api/matches/{mid}/youtube/parts/{k}/duration", json={"duration_s": 2 * P}).status_code == 200
    with SessionLocal() as db:
        for part, obs in captures:
            a = AutonomousAnalysis(match_id=mid, engine_version="live-frame-autonomy-v1", observations_json=json.dumps(obs))
            db.add(a)
            db.flush()
            db.add(MatchCapturePart(match_id=mid, session_id=f"u_m{mid}_{part}{uuid.uuid4().hex[:6]}", part=part,
                                    offset_s=2.0 * P * (part - 1), autonomous_id=a.id))
            db.commit()
    page = client.get(f"/matches/{mid}/analysis/result")
    assert page.status_code == 200
    return _text(page.text)


def test_recapture_courte_dite_avec_la_capture_precedente():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    text = _match(client, [(1, PART1), (2, PART2), (1, SHORT1)])
    assert "Partie 1 du lien capturée seulement sur 4:50 (durée de la partie : 16:00" in text, text[:6000]
    assert "de 4:50 à 16:00 de la chronologie du match, pas encore mesuré" in text
    assert ("Une capture précédente de cette partie couvrait 15:50 : le rapport ne garde que la dernière capture de chaque "
            "partie.") in text
    # captures complètes : rien
    text = _match(client, [(1, PART1), (2, PART2)])
    assert "capturée seulement sur" not in text
