"""P2-1732 : lien YouTube (une seule partie) capturé deux fois, la dernière capture (seule lue) arrêtée bien avant la
précédente (sonde 613 `sonde_youtube_capture.py --recapture courte-apres --vitesse 1`) : « Vidéo arrêtée avant la fin du
match … non filmées » laissait croire que la vidéo s'arrête là, et la capture complète était écartée sans un mot.
Désormais dit au diagnostic (« si c'est le même lien »), rien n'est fusionné ni compté."""
import json
import uuid

from services.analysis_diagnostics import shorter_than_earlier_capture
from tests.test_team_sheet_only_board_check_result_p3_1630 import _text
from tests.test_youtube_capture_then_file_p2_1545 import P, _half

FULL = _half(1, 240, (0, 0), (1, 0))
SHORT = [r for r in FULL if r["second"] < 300]


def test_pur():
    found = shorter_than_earlier_capture(SHORT, [FULL])
    assert found and found["latest_s"] == 290.3 and found["earlier_s"] == 950.3
    assert ("Une capture précédente de ce match allait plus loin (dernière lecture du tableau : Q2 0:10, score 1–0 à "
            "950,3 s, contre Q1 3:10, score 1–0 à 290,3 s pour la dernière capture) : si c'est le même lien") in found["note"]
    assert shorter_than_earlier_capture(FULL, [SHORT]) is None      # dernière capture la plus longue : rien
    assert shorter_than_earlier_capture(SHORT, [SHORT]) is None
    assert shorter_than_earlier_capture([], [FULL]) is None
    assert shorter_than_earlier_capture(SHORT, []) is None


def test_page_resultat():
    from db import SessionLocal
    from models import AutonomousAnalysis
    from tests.test_agent_import_pipeline import _client
    client = _client()

    def match(runs):
        r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                      "video_url": "https://youtu.be/AAAAAAAAAAA"}, follow_redirects=False)
        mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
        with SessionLocal() as db:
            for obs in runs:
                db.add(AutonomousAnalysis(match_id=mid, engine_version="rapid-autonomy-v1", observations_json=json.dumps(obs)))
                db.commit()
        page = client.get(f"/matches/{mid}/analysis/result")
        assert page.status_code == 200
        return _text(page.text)

    text = match([FULL, SHORT])
    assert "Une capture précédente de ce match allait plus loin" in text, text[:6000]
    assert "recapturer le lien en entier" in text
    assert "allait plus loin" not in match([SHORT, FULL])
    assert P == 480
