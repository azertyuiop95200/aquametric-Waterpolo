"""P2-1396 / P2-1397 : match en plusieurs liens YouTube (une vidéo par période) et UN JOURNAL PAR PARTIE sans colonne
« partie », video_s compté depuis le début de chaque vidéo.

P2-1396 : le signalement P2-1395 conseillait de « nommer le fichier comme sa partie vidéo » et parlait de « fichier vidéo » —
sans effet pour un lien YouTube. Il parle désormais du n° du lien dans la liste des parties.
P2-1397 : le libellé écrit devant un lien (« Q2 : https://… ») est gardé ; un journal nommé exactement comme lui (« Q2.csv »)
est lu relatif à cette partie (même règle que P2-1394 pour les fichiers vidéo : seulement si ses instants ne tiennent
QUE relatifs, durées relevées par le lecteur ; sinon rien n'est changé).
"""
import csv
import io
import uuid

from services import youtube_parts as yp

H = "periode,chrono,equipe,joueur,type,issue,video_s\n"
Q1 = H + "1,7:00,Granville,7,tir,but,5\n1,6:00,Granville,7,tir,arret,15\n"
Q2 = H + "2,7:00,Granville,4,tir,but,7\n2,6:30,Granville,4,tir,arret,11\n"
URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def _match(links, durations=(20, 12)):
    from tests.test_agent_import_pipeline import _client
    client = _client()
    r = client.post("/analysis/url/create", data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:6]}",
                                                  "video_url": URL}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    assert client.post(f"/matches/{match_id}/youtube/parts", data={"links": links},
                       follow_redirects=False).status_code == 303
    for number, duration in enumerate(durations, start=1):
        if duration:
            assert client.post(f"/api/matches/{match_id}/youtube/parts/{number}/duration",
                               json={"duration_s": duration}).status_code == 200
    return client, match_id


def _import(client, match_id, names):
    r = client.post(f"/matches/{match_id}/codage/import", data={"mode": "remplacer"}, follow_redirects=False,
                    files=[("files", (names[0], Q1.encode(), "text/csv")), ("files", (names[1], Q2.encode(), "text/csv"))])
    assert r.status_code == 303, r.text
    events = client.get(f"/api/matches/{match_id}/codage").json()["events"]
    return sorted(round(float(e["video_s"])) for e in events), client.get(r.headers["location"]).text


def test_link_label_kept_from_the_line():
    parts, errors = yp.parse_links("Q1 : youtu.be/AAAAAAAAAAA\nPartie 2 - https://youtu.be/BBBBBBBBBBB\n"
                                   "https://youtu.be/CCCCCCCCCCC\n")
    assert not errors
    assert [p.get("label") for p in parts] == ["Q1", "Partie 2", None]
    assert yp.loads(yp.dumps(parts)) == parts
    # deux liens sur une ligne : aucun libellé deviné
    parts, _ = yp.parse_links("Q1 : https://youtu.be/AAAAAAAAAAA Q2 : https://youtu.be/BBBBBBBBBBB")
    assert all("label" not in p for p in parts)


def test_unlabelled_youtube_parts_hint_speaks_of_links_not_files():
    client, match_id = _match(URL + "\nhttps://youtu.be/AAAAAAAAAAA\n")
    seconds, page = _import(client, match_id, ("journal_a.csv", "journal_b.csv"))
    assert seconds == [5, 7, 11, 15]  # rien n'est deviné sans libellé
    assert "n° du lien YouTube dans la liste des parties" in page
    assert "nommer le fichier comme sa partie" not in page


def test_journal_named_like_link_label_gets_its_offset():
    client, match_id = _match(f"Q1 : {URL}\nQ2 : https://youtu.be/AAAAAAAAAAA\n")
    seconds, page = _import(client, match_id, ("Q1.csv", "Q2.csv"))
    assert seconds == [5, 15, 27, 31]  # avant : 5, 7, 11, 15 (partie 2 dans la partie 1)
    assert "relatifs à la partie vidéo 2 « Q2 »" in page
    # libellé repris dans la liste à modifier : il n'est pas perdu au prochain enregistrement
    assert "Q2 : https://youtu.be/AAAAAAAAAAA" in client.get(f"/matches/{match_id}/codage").text


def test_unknown_duration_of_the_part_decides_nothing():
    client, match_id = _match(f"Q1 : {URL}\nQ2 : https://youtu.be/AAAAAAAAAAA\n", durations=(20, None))
    seconds, page = _import(client, match_id, ("Q1.csv", "Q2.csv"))
    assert seconds == [5, 7, 11, 15]
    assert "relatifs à la partie vidéo 2" not in page
