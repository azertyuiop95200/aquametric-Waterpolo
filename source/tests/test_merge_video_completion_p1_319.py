"""P1-319 : la même action dans deux sources (codage existant + fichier importé en « Ajouter », ou deux fichiers),
l'une SANS instant vidéo et l'autre avec, était gardée DEUX fois (clé de doublon = toutes les colonnes, video_s
compris) : but compté deux fois, score 2 – 0 au lieu de 1 – 0. Une seule ligne est gardée, l'instant la complète."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.app_bridge import merge_csv_files

H = "periode,chrono,equipe,joueur,type,issue,video_s\n"
NO_VIDEO = H + "1,7:30,A,4,tir,but,\n1,6:00,B,5,tir,arret,\n"
WITH_VIDEO = H + "1,7:30,A,4,tir,but,40\n1,6:00,B,5,tir,arret,130\n"


def test_instant_completes_the_row_without_video():
    conflicts = []
    text, parsed, errors, dup = merge_csv_files([("codage existant", NO_VIDEO), ("ev.csv", WITH_VIDEO)],
                                                conflicts=conflicts)
    assert not errors and len(parsed) == 2 and dup == 2
    assert sorted(e["video_s"] for e in parsed) == [40.0, 130.0]
    assert not conflicts  # rien « à vérifier » : une seule action, instant repris


def test_row_with_video_first_keeps_its_instant():
    _, parsed, _, dup = merge_csv_files([("a.csv", WITH_VIDEO), ("b.csv", NO_VIDEO)])
    assert len(parsed) == 2 and dup == 2 and sorted(e["video_s"] for e in parsed) == [40.0, 130.0]


def test_different_instants_or_same_file_are_not_merged():
    other = WITH_VIDEO.replace(",40\n", ",90\n")
    conflicts = []
    _, parsed, _, _ = merge_csv_files([("a.csv", WITH_VIDEO), ("b.csv", other)], conflicts=conflicts)
    assert len(parsed) == 3 and any("détails différents" in c for c in conflicts)  # inchangé : à vérifier
    # Dans un même fichier, deux lignes (avec / sans instant) restent deux actions (comportement inchangé).
    _, parsed, _, _ = merge_csv_files([("a.csv", H + "1,7:30,A,4,tir,but,\n1,7:30,A,4,tir,but,40\n")])
    assert len(parsed) == 2


def test_append_mode_does_not_double_the_score():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1319-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv",
                                                  "video_url": "https://youtu.be/AAAAAAAAAAA", "input_device": "phone"},
                    follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])

    def send(text, mode):
        return client.post(f"/matches/{match_id}/codage/import", files={"files": ("ev.csv", text.encode(), "text/csv")},
                           data={"mode": mode}, headers={"accept": "application/json"}).json()
    send(NO_VIDEO, "remplacer")
    body = send(WITH_VIDEO, "ajouter")
    assert body["evenements"] == 2 and body["doublons"] == 2 and not body["conflits"], body
    assert client.get(f"/matches/{match_id}/report.json").json()["coded_stats"]["score"] == {"A": 1, "B": 0}
