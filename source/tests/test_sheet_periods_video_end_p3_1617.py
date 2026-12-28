"""P3-1617 : feuilles par joueuse de période additionnées (« Q1.csv » … « Q4.csv »), vidéo ou captures du lien arrêtées
pendant Q3 (P2-1615) : le contrôle disait seulement « le total de la feuille n'est donc pas vérifié ». Les buts des feuilles
jusqu'à la période de l'arrêt sont comparés au dernier score lu, ceux des feuilles suivantes « pas encore vus »."""
from analytics.app_bridge import score_check

OCR = {"left": 1, "right": 1, "second": 1430.3}
CAPT = {"period": 3, "clock": 10.0, "second": 1430.3, "uncaptured_parts": [3]}
Q = {1: {"A": 1, "B": 0}, 2: {"A": 0, "B": 0}, 3: {"A": 0, "B": 1}, 4: {"A": 1, "B": 0}}


def test_feuilles_jusqu_a_l_arret_comparees_au_tableau():
    msg = score_check({"A": 2, "B": 1}, OCR, source="feuille", a_side="left", video_end=CAPT, sheet_period_goals=Q)["message"]
    assert msg.endswith("le total de la feuille n'est donc pas vérifié par le tableau. Buts des feuilles de P1 à P3 : 1–1, "
                        "comme le tableau à ce moment ; le but de la feuille de P4 n'a pas encore été vu."), msg
    # écart à ce moment : à vérifier, sans rien corriger
    bad = {**Q, 3: {"A": 1, "B": 1}, 4: {"A": 0, "B": 0}}
    msg = score_check({"A": 2, "B": 1}, OCR, source="feuille", a_side="left", video_end=CAPT, sheet_period_goals=bad)["message"]
    assert ("Buts des feuilles de P1 à P3 : 2–1, alors que le tableau affichait 1–1 à ce moment : à vérifier (but marqué à "
            "la fin de P3 après la dernière lecture, feuille ou lecture du tableau).") in msg, msg


def test_total_egal_feuille_de_p4_sans_but():
    q = {**Q, 4: {"A": 0, "B": 0}}
    check = score_check({"A": 1, "B": 1}, OCR, source="feuille", a_side="left", video_end=CAPT, sheet_period_goals=q)
    assert check["status"] == "concordant"
    assert check["message"].endswith("Buts des feuilles de P1 à P3 : 1–1, comme le tableau à ce moment ; aucun but de la "
                                     "feuille de P4."), check["message"]


def test_mi_temps_et_cas_sans_comparaison():
    halves = {"halves": True, 1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}}
    end2 = dict(CAPT, period=2)
    msg = score_check({"A": 2, "B": 1}, {"left": 1, "right": 0, "second": 900}, source="feuille", a_side="left",
                      video_end=end2, sheet_period_goals=halves)["message"]
    assert "Buts de la feuille de MT1 : 1–0, comme le tableau à ce moment ; les 2 buts de la feuille de MT2 n'ont pas encore été vus." in msg, msg
    # arrêt en P3 avec des feuilles de mi-temps : aucune feuille ne finit en P3 → rien ajouté
    msg = score_check({"A": 2, "B": 1}, OCR, source="feuille", a_side="left", video_end=CAPT, sheet_period_goals=halves)["message"]
    assert "Buts de" not in msg
    # feuille de P2 manquante : cumul impossible → rien ajouté
    gap = {k: v for k, v in Q.items() if k != 2}
    msg = score_check({"A": 2, "B": 1}, OCR, source="feuille", a_side="left", video_end=CAPT, sheet_period_goals=gap)["message"]
    assert "Buts de" not in msg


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
    sheets = [(f"Q{q}.csv", f"Equipe;Bonnet;Buts;Tirs\nGranville;5;{Q[q]['A']};4\nLille;4;{Q[q]['B']};3\n") for q in Q]
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, follow_redirects=False,
                    files=[("files", (n, t.encode(), "text/csv")) for n, t in sheets])
    assert r.status_code == 303, r.text
    html = client.get(f"/matches/{mid}/statistiques").text
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S)))
    text = text.replace("&#x27;", "'")
    assert ("Buts des feuilles de P1 à P3 : 1–1, comme le tableau à ce moment ; le but de la feuille de P4 n'a pas encore "
            "été vu.") in text, text[:3000]
