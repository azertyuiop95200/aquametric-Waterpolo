"""P3-2230 (lacune 662) : les limites de la lecture automatique (``automatic.limitations``) n'étaient jamais rendues sur la
page résultat — notamment celles de chaque capture d'un lien YouTube en plusieurs parties (lecture accélérée recalée,
images de la source non conservées) ; seules celles de la Vision l'étaient."""
import json
import uuid

from analysis_result_clean_v2 import _automatic_limits
from tests.test_youtube_parts_overlap_p1_1544 import _readings

SPEED = "Browser ingest used 2× playback; timestamps and durations shown by AquaMetric are remapped to the original replay timeline."


def test_grouped_translated_and_deduplicated():
    head = "Rapport automatique agrégé de 2 parties YouTube capturées séparément (1, 2)."
    automatic = {"limitations": [head, f"Partie 1 : {SPEED}", f"Partie 2 : {SPEED}", "Partie 2 : Propre à la 2.",
                                 "Recouvrement mesuré : la vidéo 2 reprend environ 40 s avant la fin de la vidéo 1."]}
    out = _automatic_limits(automatic, {"limitations": [head]})
    assert len(out) == 2 and out[1] == "Partie 2 : Propre à la 2."
    assert not any("Recouvrement mesuré" in x or x == head for x in out)
    assert out[0] == "Capture lue en vitesse ×2 dans le navigateur : les instants et durées affichés sont recalés sur la durée réelle de la vidéo."
    assert _automatic_limits({"limitations": [SPEED, None, ""]}, {}) == [_automatic_limits({"limitations": [SPEED]}, {})[0]]
    assert _automatic_limits({}, {}) == []
    three = {"limitations": [f"Partie {n} : {SPEED}" for n in (1, 3)] + ["Partie 2 : Autre."]}
    assert _automatic_limits(three, {})[0].startswith("Parties 1, 3 : Capture lue")


def test_result_page_shows_capture_limits():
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
    page = client.get(f"/matches/{mid}/analysis/result").text
    assert 'id="automaticLimits"' in page
    block = page.split('id="automaticLimits"')[1].split("</div>")[0]
    assert "Capture lue en vitesse ×2" in block and "Partie 1 :" not in block and "Recouvrement mesuré" not in block


def test_remaining_english_limits_translated():
    from services.limitation_labels import limitation_fr
    assert limitation_fr(SPEED).startswith("Capture lue en vitesse ×2")
    assert limitation_fr("Visual baseline completed on 42 sampled frames. This is pre-analysis, not event recognition.") == (
        "Analyse visuelle de base faite sur 42 images échantillonnées : c'est une pré-analyse, pas une reconnaissance "
        "d'événements.")
    assert limitation_fr("Texte inconnu") == "Texte inconnu"
