"""P3-1613 : match en 3 liens YouTube (Q1–Q2, Q3, Q4) ; parties 1 et 3 capturées, partie 2 (Q3) pas encore. Seule l'en-tête
« Parties non capturées : 2 » le disait ; la période qu'elle contient n'était nommée nulle part (aucun changement de
période n'est lu à travers une partie manquante). Le message dit désormais ce qui n'est pas encore mesuré, et le score lu
avant / après."""
import json
import re
import uuid

from services.analysis_diagnostics import analysis_diagnostics, uncaptured_middle_parts
from services.youtube_parts import aggregate_captures
from tests.test_youtube_capture_then_file_p2_1545 import P, _half, _row

PART1 = _half(1, 240, (0, 0), (1, 0))
PART3 = [_row(g + .3, 4, P - g, 1, 0 if g < 200 else 1) for g in range(0, P, 10)]


def _agg(part3=PART3):
    return aggregate_captures([{"part": 1, "offset_s": 0, "automatic": {"available": True, "observations": PART1}},
                               {"part": 3, "offset_s": 3 * P, "automatic": {"available": True, "observations": part3}}], 3)


def test_partie_du_milieu_nommee_avec_ses_periodes():
    agg = _agg()
    mid = {"captured": agg["parts"], "missing": agg["missing_parts"]}
    before = analysis_diagnostics(agg["automatic"], [])
    assert "Q3" not in before["message"]  # sans le correctif : rien ne nomme Q3
    diag = analysis_diagnostics(agg["automatic"], [], uncaptured_middle=mid, period_s=480)
    assert ("Partie 2 du lien pas encore capturée (dernière lecture du tableau avant : Q2 0:10, score 1–0 à 950,3 s de la "
            "chronologie du match, partie 1 ; première lecture après : Q4 8:00, score 1–0 à 1440,3 s, partie 3) : fin de Q2 et "
            "Q3 pas encore mesurées") in diag["message"]
    assert "Score lu inchangé (1–0) avant et après." in diag["message"]
    assert "absente" not in diag["message"] and "non filmée" not in diag["message"]
    assert diag["uncaptured_middle"][0]["parts"] == [2] and diag["uncaptured_middle"][0]["periods"] == [3]


def test_score_change_debut_non_affirme_sans_duree():
    # Partie 3 commencée à Q4 6:00, déjà 2–0 : but(s) pendant la partie 2 ; durée non réglée → début de Q4 non affirmé.
    rows = [_row(g + .3, 4, 360 - g, 2, 0) for g in range(0, 300, 10)]
    agg = _agg(rows)
    out = uncaptured_middle_parts(agg["automatic"]["observations"], agg["parts"], agg["missing_parts"])
    assert len(out) == 1 and "début de Q4" not in out[0]["label"]
    assert "Score lu 1–0 avant, 2–0 après : but(s) marqué(s) pendant cette partie, pas encore vu(s)." in out[0]["label"]
    out = uncaptured_middle_parts(agg["automatic"]["observations"], agg["parts"], agg["missing_parts"], period_s=480)
    assert "fin de Q2, Q3 et début de Q4 pas encore mesurés" in out[0]["label"]
    # Partie manquante à la fin seulement (P2-1612) ou au début : pas ce message.
    assert uncaptured_middle_parts(agg["automatic"]["observations"], [1], [2, 3]) == []
    assert uncaptured_middle_parts(agg["automatic"]["observations"], [3], [1, 2]) == []


def _text(html):
    html = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_de_bout_en_bout_page_resultat():
    from db import SessionLocal
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis
    from tests.test_agent_import_pipeline import _client
    client = _client()
    links = "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/BBBBBBBBBBB\nhttps://youtu.be/CCCCCCCCCCC"
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                  "video_url": links}, follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    for part in (1, 2):
        assert client.post(f"/api/matches/{mid}/youtube/parts/{part}/duration",
                           json={"duration_s": (2 if part == 1 else 1) * P}).status_code == 200
    with SessionLocal() as db:
        for part, obs, offset in ((1, PART1, 0.0), (3, PART3, 3.0 * P)):
            a = AutonomousAnalysis(match_id=mid, engine_version="live-frame-autonomy-v1", observations_json=json.dumps(obs))
            db.add(a)
            db.flush()
            db.add(MatchCapturePart(match_id=mid, session_id=f"u_m{mid}_{part}{uuid.uuid4().hex[:6]}", part=part,
                                    offset_s=offset, autonomous_id=a.id))
        db.commit()
    page = _text(client.get(f"/matches/{mid}/analysis/result").text)
    assert "Partie 2 du lien pas encore capturée" in page and "Q3 pas encore mesurée" in page
    assert "Période Q3 absente" not in page and "Vidéo arrêtée avant la fin" not in page
