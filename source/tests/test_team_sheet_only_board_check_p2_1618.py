"""P2-1618 : tableau de totaux par équipe importé SEUL (sans feuille par joueuse ni codage), vidéo analysée (tableau de score
lu) : la page Statistiques ne comparait pas ses buts au tableau de score, et ne disait même pas le score lu (sonde du passage
601). Les buts du tableau d'équipes sont maintenant contrôlés comme ceux d'une feuille de totaux, nommés « tableau d'équipes »."""
from match_stats_routes import _team_sheet_wording


def test_libelle_tableau_d_equipes():
    msg = ("Dernier score relu au tableau à 1430 s : 1–1 ; d'après les noms lus sur le bandeau, cela fait 1–1 dans l'ordre du "
           "total de la feuille importée (2–1), égal pour une équipe, en dessous pour l'autre : … le total de la feuille "
           "n'est donc pas vérifié par le tableau.")
    out = _team_sheet_wording(msg)
    assert "du total du tableau d'équipes importé (2–1)" in out and "le total du tableau d'équipes n'est" in out
    assert "feuille" not in out
    assert _team_sheet_wording("Écart … des buts manquent dans la feuille de totaux.").endswith("dans le tableau d'équipes.")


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

    def page(table):
        r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, follow_redirects=False,
                        files=[("files", ("bilan.csv", table.encode(), "text/csv"))])
        assert r.status_code == 303, r.text
        html = client.get(f"/matches/{mid}/statistiques").text
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", " ", html,
                                                                  flags=re.S))).replace("&#x27;", "'")

    text = page("Statistique;Granville;Lille\nButs;2;1\nTirs;14;9\n")
    # P2-2532 : match en 3 liens : instant dans la chronologie du match et dans la vidéo du lien (plus « à 1430 s »)
    assert ("Contrôle avec le tableau de score relu par la vidéo : Dernier score relu au tableau à 1430,3 s de la chronologie "
            "du match (470,3 s de la vidéo 2) : 1–1 ; d'après les "
            "noms lus sur le bandeau, cela fait 1–1 dans l'ordre du total du tableau d'équipes importé (2–1)") in text, text[:4000]
    assert "le total du tableau d'équipes n'est donc pas vérifié par le tableau" in text
    # buts du tableau d'équipes au-dessous du score lu : écart dit
    text = page("Statistique;Granville;Lille\nButs;0;1\nTirs;14;9\n")
    assert "Écart à vérifier : le tableau affiche 1–1 à 1430,3 s de la chronologie du match (470,3 s de la vidéo 2)" in text and "dans le tableau d'équipes." in text, text[:4000]
