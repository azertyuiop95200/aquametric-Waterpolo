"""P2-1615 : feuille de totaux importée, vidéo (ou captures d'un match en plusieurs liens YouTube) arrêtée avant la fin du
match. Le contrôle avec le tableau disait seulement « la lecture du tableau peut s'arrêter avant la fin du match » (tableau
sous le total de la feuille), ou « correspond au dernier score relu » sans dire que la fin du match n'est pas relue (sonde
du passage 601). La cause connue est maintenant dite ; statut inchangé ; écart inchangé ; sans fin de vidéo : inchangé."""
from analytics.app_bridge import score_check

OCR = {"left": 1, "right": 1, "second": 1430.3}
END = {"period": 3, "clock": 10.0, "second": 1430.3}
CAPT = dict(END, uncaptured_parts=[3])


def test_feuille_au_dessus_du_tableau_cause_dite():
    base = score_check({"A": 2, "B": 1}, OCR, source="feuille", a_side="left")
    assert base["message"].endswith("la lecture du tableau peut s'arrêter avant la fin du match.")
    check = score_check({"A": 2, "B": 1}, OCR, source="feuille", a_side="left", video_end=CAPT)
    assert check["status"] == "partiel"
    assert check["message"].endswith(
        "égal pour une équipe, en dessous pour l'autre : les captures du lien s'arrêtent avant la fin du match (dernier "
        "chrono lu au tableau : P3 0:10, à 1430,3 s ; partie 3 du lien pas encore capturée) : les buts marqués ensuite "
        "n'ont pas encore été vus, le total de la feuille n'est donc pas vérifié par le tableau."), check["message"]
    video = score_check({"A": 2, "B": 1}, OCR, source="feuille", a_side="left", video_end=END)["message"]
    assert ("la vidéo s'arrête avant la fin du match (dernier chrono lu au tableau : P3 0:10, à 1430,3 s) : les buts "
            "marqués ensuite n'ont pas été filmés") in video and "capturée" not in video


def test_feuille_egale_au_tableau_fin_non_verifiee():
    check = score_check({"A": 1, "B": 1}, OCR, source="feuille", a_side="left", video_end=CAPT)
    assert check["status"] == "concordant"
    assert ("Tableau relu seulement jusqu'à P3 0:10, à 1430,3 s (captures du lien arrêtées avant la fin du match ; "
            "partie 3 du lien pas encore capturée) : d'après la feuille, aucun but n'est marqué ensuite ; la fin du match "
            "n'est pas vérifiée par le tableau.") in check["message"], check["message"]
    video = score_check({"A": 1, "B": 1}, OCR, source="feuille", video_end=END)["message"]
    assert "(vidéo arrêtée avant la fin du match)" in video and "ordre des équipes à confirmer" in video


def test_ecart_et_codage_inchanges():
    ecart = score_check({"A": 0, "B": 1}, OCR, source="feuille", a_side="left")
    assert score_check({"A": 0, "B": 1}, OCR, source="feuille", a_side="left", video_end=CAPT) == ecart
    codage = score_check({"A": 2, "B": 1}, OCR, a_side="left")
    assert score_check({"A": 2, "B": 1}, OCR, a_side="left", video_end=CAPT) == codage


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
    sheet = "Equipe;Bonnet;Buts;Tirs\nGranville;5;2;4\nLille;4;1;3\n"
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, follow_redirects=False,
                    files=[("files", ("feuille.csv", sheet.encode(), "text/csv"))])
    assert r.status_code == 303, r.text
    html = client.get(f"/matches/{mid}/statistiques").text
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S)))
    text = text.replace("&#x27;", "'")
    # P2-2532 : match en plusieurs liens : instant dans la chronologie du match et dans la vidéo du lien (plus « 1430,3 s »)
    # P3-2613 : période écrite « P3 » comme partout sur la page Statistiques (le diagnostic vidéo dit « Q3 »)
    assert ("les captures du lien s'arrêtent avant la fin du match (dernier chrono lu au tableau : P3 0:10, à 1430,3 s de la "
            "chronologie du match (470,3 s de la vidéo 2) ; partie 3 du lien pas encore capturée)") in text, text[:3000]
    assert "la lecture du tableau peut s'arrêter avant la fin du match" not in text
