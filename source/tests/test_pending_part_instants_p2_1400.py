"""P2-1400 : match en plusieurs liens YouTube, fichier de stats à colonne « partie » importé AVANT que la durée des
liens précédents soit relevée (stats importées à la création du match). L'instant vidéo des lignes des parties 2, 3…
était retiré (P1-317, voulu : décalage inconnu) et rien ne le recalait une fois les durées relevées, ni ne le rappelait.

Désormais l'instant relatif du fichier est gardé à part et posé (instant + début de la partie) dès que la partie est
calée — jamais deviné : action introuvable / modifiée / ambiguë, instant plus long que la partie = rien n'est posé."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from analytics.app_bridge import PENDING_PART_INSTANTS, merge_csv_files

HEAD = "periode,chrono,equipe,joueur,type,issue,partie,video_s\n"
ROWS = ("1,7:30,A,4,tir,but,1,40\n1,6:55,B,5,tir,arret,1,80\n2,5:00,A,7,tir,but,2,100\n"
        "3,4:00,B,9,tir,but,3,50\n4,2:00,B,9,tir,but,3,90\n")


def _client():
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21400-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _youtube_match(client):
    r = client.post("/analysis/url/create", data={
        "team_name": "Granville", "opponent": "Rivales", "video_url": "https://youtu.be/AAAAAAAAAAA",
        "extra_video_urls": "https://youtu.be/BBBBBBBBBBB\nhttps://youtu.be/CCCCCCCCCCC", "input_device": "phone"},
        follow_redirects=False)
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def _import(client, match_id, text=HEAD + ROWS, mode="remplacer"):
    return client.post(f"/matches/{match_id}/codage/import", files={"files": ("ev.csv", text.encode(), "text/csv")},
                       data={"mode": mode}, headers={"accept": "application/json"}).json()


def _videos(client, match_id):
    events = client.get(f"/api/matches/{match_id}/codage").json()["events"]
    return {(e["periode"], e["chrono"]): e["video_s"] for e in events}


def test_merge_reports_the_relative_instants_it_removed():
    sink = []
    token = PENDING_PART_INSTANTS.set(sink)
    try:
        _, parsed, errors, _ = merge_csv_files([("ev.csv", HEAD + ROWS)], part_offsets=[0.0], part_count=3)
    finally:
        PENDING_PART_INSTANTS.reset(token)
    assert not errors and len(parsed) == 5
    assert sorted((i["partie"], i["video_rel"], i["periode"]) for i in sink) == [(2, "100", "2"), (3, "50", "3"), (3, "90", "4")]
    # sans liste posée par l'appelant : aucun effet (comportement P1-317 inchangé)
    _, parsed, _, _ = merge_csv_files([("ev.csv", HEAD + ROWS)], part_offsets=[0.0], part_count=3)
    assert all("_video_rel" not in e for e in parsed)


def test_durations_recorded_later_place_the_removed_instants():
    client = _client()
    match_id = _youtube_match(client)
    body = _import(client, match_id)
    assert body["evenements"] == 5 and body["instants_video_retires"], body
    assert _videos(client, match_id)[("2", "5:00")] == ""
    page = client.get(f"/matches/{match_id}/codage").text
    assert 'id="pendingPartInstants"' in page and "3 instants vidéo du fichier importé en attente" in page
    rev = client.get(f"/api/matches/{match_id}/codage").json()["revision"]
    j = client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 600, "revision": rev}).json()
    # partie 2 calée mais sa durée inconnue : impossible de vérifier que 100 s y tient -> en attente (P1-226)
    assert j["instants_recales"] == 0 and j["instants_en_attente"] == 3, j
    j = client.post(f"/api/matches/{match_id}/youtube/parts/2/duration",
                    json={"duration_s": 500, "revision": rev}).json()
    assert j["instants_recales"] == 3 and j["instants_en_attente"] == 0 and j["revision"] == rev + 1, j
    assert _videos(client, match_id)[("2", "5:00")] == "700"  # 100 s dans la partie 2 + 600 s
    videos = _videos(client, match_id)
    assert videos[("3", "4:00")] == "1150" and videos[("4", "2:00")] == "1190" and videos[("1", "7:30")] == "40"
    assert 'id="pendingPartInstants"' not in client.get(f"/matches/{match_id}/codage").text
    assert client.get(f"/matches/{match_id}/report.json").json()["coded_stats"]["score"] == {"A": 2, "B": 2}


def test_page_with_unsaved_changes_is_not_overwritten_then_page_load_places_them():
    client = _client()
    match_id = _youtube_match(client)
    _import(client, match_id)
    client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 600, "revision": 999})
    j = client.post(f"/api/matches/{match_id}/youtube/parts/2/duration", json={"duration_s": 500, "revision": 999}).json()
    assert j.get("instants_a_recaler") == 3 and "instants_recales" not in j, j
    assert _videos(client, match_id)[("2", "5:00")] == ""
    page = client.get(f"/matches/{match_id}/codage").text  # ouverture suivante : posés
    assert "3 instants vidéo du fichier importé posés" in page
    assert _videos(client, match_id)[("2", "5:00")] == "700"


def test_edited_or_ambiguous_actions_and_too_long_instants_are_never_placed():
    client = _client()
    match_id = _youtube_match(client)
    rows = ("1,7:30,A,4,tir,but,1,40\n2,5:00,A,7,tir,but,2,100\n2,5:00,A,7,tir,but,2,130\n"
            "2,3:00,B,9,tir,arret,2,900\n2,1:00,A,8,tir,but,2,20\n")
    body = _import(client, match_id, HEAD + rows)
    assert body["evenements"] == 5, body
    # action « 2, 1:00 » modifiée à la main (chrono corrigé) avant le calage
    data = client.get(f"/api/matches/{match_id}/codage").json()
    for e in data["events"]:
        if e["chrono"] == "1:00":
            e["chrono"] = "1:05"
    saved = client.post(f"/api/matches/{match_id}/codage", json={"events": data["events"], "revision": data["revision"],
                                                                 "equipes": data["equipes"]}).json()
    client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 600, "revision": saved["revision"]})
    j = client.post(f"/api/matches/{match_id}/youtube/parts/2/duration", json={"duration_s": 500}).json()
    videos = sorted((e["chrono"], e["video_s"]) for e in client.get(f"/api/matches/{match_id}/codage").json()["events"])
    # deux buts à 5:00 de la même joueuse : quelle action a quel instant n'est pas tranchable -> rien n'est posé
    assert [v for c, v in videos if c == "5:00"] == ["", ""], videos
    assert dict(videos)["1:05"] == "" and dict(videos)["3:00"] == ""  # modifiée : rien ; 900 s > partie 2 de 500 s
    page = client.get(f"/matches/{match_id}/codage").text
    assert "au-delà de la durée de la partie 2" in page


def test_changing_the_links_forgets_pending_instants():
    client = _client()
    match_id = _youtube_match(client)
    _import(client, match_id)
    r = client.post(f"/matches/{match_id}/youtube/parts", data={
        "links": "https://youtu.be/AAAAAAAAAAA\nhttps://youtu.be/DDDDDDDDDDD\nhttps://youtu.be/CCCCCCCCCCC", "force": "1"},
        follow_redirects=False)
    assert r.status_code == 303, r.text
    client.post(f"/api/matches/{match_id}/youtube/parts/1/duration", json={"duration_s": 600})
    client.post(f"/api/matches/{match_id}/youtube/parts/2/duration", json={"duration_s": 500})
    assert _videos(client, match_id)[("2", "5:00")] == ""
    assert 'id="pendingPartInstants"' not in client.get(f"/matches/{match_id}/codage").text


def test_stats_imported_when_creating_the_youtube_match_are_placed_later():
    client = _client()
    r = client.post("/stats/import/new", files=[("files", ("ev.csv", (HEAD + ROWS).encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Rivales",
                          "video_url": "https://youtu.be/AAAAAAAAAAA",
                          "extra_video_urls": "https://youtu.be/BBBBBBBBBBB\nhttps://youtu.be/CCCCCCCCCCC"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    assert _videos(client, match_id)[("2", "5:00")] == ""
    for number, duration in ((1, 600), (2, 500)):
        client.post(f"/api/matches/{match_id}/youtube/parts/{number}/duration", json={"duration_s": duration})
    videos = _videos(client, match_id)
    assert (videos[("2", "5:00")], videos[("3", "4:00")], videos[("4", "2:00")]) == ("700", "1150", "1190"), videos
