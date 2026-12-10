"""P2-234 : nom de la gardienne lu dans les fichiers de stats importés (« 1 Martin » dans la colonne gardienne,
colonne « Nom gardienne », JSON « goalkeeper: {cap, name} »). Avant : bonnet seul gardé, nom perdu (rapport « Par
gardienne » et effectif_lu.csv sans nom). La gardienne est rattachée à l'équipe ADVERSE de la tireuse."""
import os

from analytics.app_bridge import merge_csv_files
from analytics.events import compute, load_events
from analytics.report import build

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _merge(files, conflicts=None):
    merged, _, errors, _ = merge_csv_files(files, conflicts=conflicts)
    assert not errors, errors
    return merged


def test_cap_name_cell_in_goalkeeper_column_attached_to_opponent():
    merged = _merge([("m.csv", "periode,chrono,equipe,joueur,type,issue,gardienne\n"
                               "1,7:00,A,4,tir,arret,1 Martin\n1,6:00,A,5,tir,but,1\n")])
    events, errors = load_events(merged)
    assert not errors
    assert [e["gardienne"] for e in events] == ["1", "1"]
    names = compute(events)["noms_joueuses"]
    assert names[("B", "1")] == "Martin"
    assert ("A", "1") not in names


def test_goalkeeper_name_column_and_only_name_column():
    merged = _merge([("m.csv", "Period,Clock,Team,Cap,Event,Result,Goalkeeper,Goalkeeper name\n"
                               "1,7:00,B,9,shot,saved,13,Léa Roux\n")])
    names = compute(load_events(merged)[0])["noms_joueuses"]
    assert names[("A", "13")] == "Léa Roux"
    # seule une colonne « nom de la gardienne » : elle identifie la gardienne (comme « Player » seul)
    merged = _merge([("m.csv", "periode,chrono,equipe,joueur,type,issue,nom_gardienne\n1,7:00,A,4,tir,arret,Roux\n")])
    assert load_events(merged)[0][0]["gardienne"] == "Roux"


def test_two_names_for_one_goalkeeper_flagged_and_shown_in_report():
    conflicts = []
    merged = _merge([("m.csv", "periode,chrono,equipe,joueur,type,issue,gardienne\n"
                               "1,7:00,A,4,tir,arret,1 Martin\n1,6:00,A,5,tir,arret,1 Marten\n"
                               "1,5:00,B,3,tir,but,\n")], conflicts)
    assert any("bonnet 1" in c and "Martin" in c and "Marten" in c for c in conflicts)
    events, _ = load_events(merged)
    assert {e["nom_gardienne"] for e in events if e["gardienne"]} == {"Martin"}
    html = build(compute(events), events=events)
    assert 'id="gardiennes"' in html and "Martin" in html and "Marten" not in html


def test_json_goalkeeper_object_and_second_cap_column():
    j = ('{"events":[{"period":1,"clock":"7:00","team":"A","cap":4,"type":"shot","result":"saved",'
         '"goalkeeper":{"cap":1,"name":"Martin"}}]}')
    events, _ = load_events(_merge([("m.json", j)]))
    assert (events[0]["gardienne"], events[0]["nom_gardienne"]) == ("1", "Martin")
    # deuxième colonne gardienne qui porte un bonnet : jamais lue comme un nom
    events, _ = load_events(_merge([("m.csv", "periode,chrono,equipe,joueur,type,issue,gardienne,goalkeeper\n"
                                              "1,7:00,A,4,tir,arret,,3\n")]))
    assert (events[0]["gardienne"], events[0]["nom_gardienne"]) == ("3", "")


def test_real_app_import_shows_goalkeeper_name_and_survives_coding_save():
    import uuid
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2234-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    csv_text = ("periode,chrono,equipe,joueur,type,issue,gardienne\n"
                "1,7:00,A,4,tir,arret,1 Martin\n1,6:00,A,5,tir,but,1\n1,5:00,B,3,tir,but,\n")
    r = client.post("/stats/import/new", files=[("files", ("gk.csv", csv_text.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    assert "Martin" in client.get(f"/matches/{match_id}/statistiques").text
    assert "Martin" in client.get(f"/matches/{match_id}/statistiques_joueuses.csv").text
    got = client.get(f"/api/matches/{match_id}/codage").json()
    assert any(e.get("nom_gardienne") == "Martin" for e in got["events"])
    # la page de codage renvoie ses événements tels quels : le nom reste après un enregistrement
    saved = client.post(f"/api/matches/{match_id}/codage", json=got)
    assert saved.status_code == 200, saved.text
    assert "Martin" in client.get(f"/matches/{match_id}/statistiques_joueuses.csv").text
