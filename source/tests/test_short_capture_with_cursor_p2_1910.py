"""P2-1910 : partie du lien ouverte plus loin (curseur YouTube « &t=465s ») et recapturée trop court (sonde 631
`sonde_youtube_capture.py --parties 2 --recapture courte-apres --vitesse 1 --debut 465`) : « Partie 1 du lien capturée
seulement sur 8:12 » alors que la capture n'a lu que 0:28 (de 7:45 à 8:13) — la durée décodée (relative) et la dernière
lecture (instant de la partie) étaient mélangées, et la capture précédente « couvrait 9:14 » (instant atteint, pas une durée)."""
import json
import uuid

from services.analysis_diagnostics import short_captured_parts, short_part_span
from tests.test_short_capture_of_part_p2_1731 import PART1, PART2, SHORT1
from tests.test_team_sheet_only_board_check_result_p3_1630 import _text
from tests.test_youtube_capture_then_file_p2_1545 import P

CURSOR = 120.0
CUR1 = [r for r in PART1 if r["second"] >= CURSOR]   # lien ouvert à 2:00
CUR_SHORT = [r for r in CUR1 if r["second"] < 300]   # recapture arrêtée vers 5:00


def test_pur_libelle_avec_curseur():
    assert short_part_span(290.3) == "sur 4:50"
    assert short_part_span(290.3, 0.2) == "sur 4:50"
    assert short_part_span(493.0, 465.0) == "de 7:45 à 8:13, soit 0:28 lues"
    out = short_captured_parts(SHORT1 + [dict(r, second=r["second"] + 2 * P) for r in PART2],
                               [{"part": 1, "offset_s": 0.0, "captured_s": 290.3, "duration_s": 2.0 * P,
                                 "earlier_longer_s": 950.0, "start_s": 120.0}])
    label = out[0]["label"]
    assert label.startswith("Partie 1 du lien capturée seulement de 2:00 à 4:50, soit 2:50 lues (durée de la partie : 16:00")
    assert "de 4:50 à 16:00 de la chronologie du match, pas encore mesuré" in label
    assert "Une capture précédente de cette partie allait jusqu’à 15:50 de la partie" in label
    assert out[0]["start_s"] == 120.0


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
        for part, obs, start in captures:
            a = AutonomousAnalysis(match_id=mid, engine_version="live-frame-autonomy-v1", observations_json=json.dumps(obs),
                                   summary_json=json.dumps({"source_time_offset_seconds": start}))
            db.add(a)
            db.flush()
            db.add(MatchCapturePart(match_id=mid, session_id=f"u_m{mid}_{part}{uuid.uuid4().hex[:6]}", part=part,
                                    offset_s=2.0 * P * (part - 1), autonomous_id=a.id))
            db.commit()
    page = client.get(f"/matches/{mid}/analysis/result")
    assert page.status_code == 200
    return _text(page.text)


def test_recapture_courte_avec_curseur_de_bout_en_bout():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    text = _match(client, [(1, CUR1, CURSOR), (2, PART2, 0.0), (1, CUR_SHORT, CURSOR)])
    last = max(r["second"] for r in CUR_SHORT)
    span = f"de 2:00 à {int(last) // 60}:{int(last) % 60:02d}, soit {int(last - CURSOR) // 60}:{int(last - CURSOR) % 60:02d} lues"
    assert f"Partie 1 du lien capturée seulement {span} (durée de la partie : 16:00" in text, text[:6000]
    assert "allait jusqu’à 15:50 de la partie" in text
    assert "couvrait 15:50" not in text
    # sans curseur : libellé historique inchangé
    text = _match(client, [(1, PART1, 0.0), (2, PART2, 0.0), (1, SHORT1, 0.0)])
    assert "Partie 1 du lien capturée seulement sur 4:50 (durée de la partie : 16:00" in text
