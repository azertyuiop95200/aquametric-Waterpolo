"""P1-317 : match en plusieurs liens YouTube dont les durées des parties précédentes ne sont pas encore relevées.
Un fichier de codage avec une colonne « partie » perdait toutes les lignes des parties 2, 3… (« partie 2 inconnue »),
buts compris, alors que ces lignes sont datées par période / chrono : le score tombait de 2 – 2 à 1 – 0 (seule la partie 1 restait). Les lignes
sont gardées, seul leur instant vidéo est retiré (jamais deviné) et signalé « à vérifier »."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.app_bridge import merge_csv_files

HEAD = "periode,chrono,equipe,joueur,type,issue,partie,video_s\n"
ROWS = ("1,7:30,A,4,tir,but,1,40\n1,6:55,B,5,tir,arret,1,80\n2,5:00,A,7,tir,but,2,100\n"
        "3,4:00,B,9,tir,but,3,50\n4,2:00,B,9,tir,but,3,900\n")


def test_rows_of_an_existing_uncalibrated_part_are_kept_without_video():
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("ev.csv", HEAD + ROWS)], conflicts=conflicts, part_offsets=[0.0],
                                           part_count=3)
    assert not errors, errors
    assert len(parsed) == 5
    videos = sorted((e["periode"], e["video_s"]) for e in parsed)
    assert videos[0] == (1, 40.0) and all(v in (None, "") for p, v in videos if p > 1), videos
    notice = [c for c in conflicts if c.startswith("instant vidéo")]
    assert len(notice) == 1 and "3 lignes (4, 5, 6) en parties 2, 3" in notice[0] and "lien vidéo retiré" in notice[0]


def test_partially_calibrated_parts_keep_their_offset():
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("ev.csv", HEAD + ROWS)], conflicts=conflicts, part_offsets=[0.0, 600.0],
                                           part_count=3)
    assert not errors, errors
    by_period = {e["periode"]: e["video_s"] for e in parsed if e["periode"] < 3}
    assert by_period[2] == 700.0  # 100 s dans la partie 2 + 600 s
    assert any("2 lignes (5, 6) en partie 3" in c for c in conflicts)


def test_part_beyond_the_match_parts_is_still_rejected():
    _, parsed, errors, _ = merge_csv_files([("ev.csv", HEAD + "1,7:00,A,4,tir,but,4,10\n")], part_offsets=[0.0],
                                           part_count=3)
    assert not parsed and "partie 4 inconnue" in errors[0]


def test_youtube_match_import_keeps_goals_of_uncalibrated_parts():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p1317-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={
        "team_name": "Granville", "opponent": "Rivales", "video_url": "https://youtu.be/AAAAAAAAAAA",
        "extra_video_urls": "https://youtu.be/BBBBBBBBBBB\nhttps://youtu.be/CCCCCCCCCCC", "input_device": "phone"},
        follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    r = client.post(f"/matches/{match_id}/codage/import", files={"files": ("ev.csv", (HEAD + ROWS).encode(), "text/csv")},
                    data={"mode": "remplacer"}, headers={"accept": "application/json"})
    body = r.json()
    assert body["evenements"] == 5 and not body["erreurs"], body
    assert len(body["instants_video_retires"]) == 1 and "parties 2, 3" in body["instants_video_retires"][0]
    assert client.get(f"/matches/{match_id}/report.json").json()["coded_stats"]["score"] == {"A": 2, "B": 2}
    page = client.get(f"/matches/{match_id}/statistiques?import=1").text
    assert "partie 2 inconnue" not in page
    # avis d'import : titre générique (ce ne sont pas des instants « au-delà de la fin de la vidéo »)
    assert 'id="videoBeyondEnd"' in page and "Instants vidéo retirés, à vérifier" in page and "non calées" in page
    # Une fois les durées relevées, le même fichier réimporté lie la vidéo de chaque partie.
    client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 600})
    client.post(f"/api/matches/{match_id}/youtube/parts/2/duration", json={"duration_s": 500})
    body = client.post(f"/matches/{match_id}/codage/import",
                       files={"files": ("ev.csv", (HEAD + ROWS).encode(), "text/csv")},
                       data={"mode": "remplacer"}, headers={"accept": "application/json"}).json()
    assert body["evenements"] == 5 and not body["instants_video_retires"] and not body["erreurs"], body


def test_coding_page_import_alert_mentions_removed_video_links():
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / "templates" / "match_coding.html").read_text(encoding="utf-8")
    assert "j.instants_video_retires&&j.instants_video_retires.length?' · à vérifier : '" in html
