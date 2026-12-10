"""P2-230 : nom des joueuses lu dans les fichiers de stats importés (colonne « Nom », « Player » à côté du bonnet,
ou « 7 Dupont »). Avant : colonne « non lue », rapport et tableur limités à « #7 ». Le nom est rattaché au bonnet ET
à l'équipe (une faute obtenue retournée ne nomme jamais une joueuse de l'autre équipe) ; deux noms pour un bonnet =
premier gardé, écart signalé."""
import os
import uuid

from analytics.app_bridge import merge_csv_files
from analytics.events import compute, load_events
from analytics.stats_export import players_csv

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _merge(text, conflicts=None):
    merged, _, errors, _ = merge_csv_files([("m.csv", text)], conflicts=conflicts)
    assert not errors, errors
    return merged


def test_name_column_attached_to_cap_and_team():
    merged = _merge("periode,chrono,equipe,joueur,nom,type,issue\n1,7:00,A,4,Alice Martin,tir,but\n"
                    "1,6:30,A,4,,tir,arret\n1,6:00,B,7,Zoe,faute,obtenue\n1,5:00,B,7,,tir,but\n1,4:00,A,7,,tir,arret\n")
    events, _ = load_events(merged)
    names = compute(events)["noms_joueuses"]
    assert names[("A", "4")] == "Alice Martin"
    assert names[("B", "7")] == "Zoe"  # provocatrice de la faute obtenue : équipe B, jamais l'A#7
    assert ("A", "7") not in names


def test_player_column_next_to_cap_and_cap_name_cell():
    merged = _merge("Period,Clock,Team,Cap,Player,Event,Result\n1,7:00,A,4,Alice Martin,shot,goal\n")
    assert load_events(merged)[0][0]["nom"] == "Alice Martin"
    merged = _merge("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,7 Dupont,tir,but\n1,6:00,A,7,tir,arret\n")
    events, _ = load_events(merged)
    assert [(e["joueur"], e["nom"]) for e in events] == [("7", "Dupont"), ("7", "Dupont")]


def test_two_names_for_one_cap_are_flagged():
    conflicts = []
    _merge("periode,chrono,equipe,joueur,nom,type,issue\n1,7:00,A,4,Alice,tir,but\n1,6:00,A,4,Alicia,tir,arret\n",
           conflicts)
    assert any("bonnet 4" in c and "Alice" in c and "Alicia" in c for c in conflicts)


def test_names_survive_duplicate_file_and_feed_players_csv():
    plain = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n"
    named = "periode,chrono,equipe,joueur,nom,type,issue\n1,7:00,A,4,Alice Martin,tir,but\n"
    merged, _, errors, dup = merge_csv_files([("a.csv", plain), ("b.csv", named)], conflicts=[])
    assert not errors and dup == 1
    events, _ = load_events(merged)
    assert len(events) == 1 and events[0]["nom"] == "Alice Martin"
    csv_text = players_csv(compute(events))
    header, row = csv_text.splitlines()[:2]
    assert header.split(",")[-1] == "nom" and row.split(",")[-1] == "Alice Martin"  # aucune faute codée ici


def test_statistics_page_shows_imported_names():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2230-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    csv = "periode,chrono,equipe,joueur,nom,type,issue\n1,7:30,A,4,Alice Martin,tir,but\n1,6:55,B,7,,tir,arret\n"
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    page = client.get(f"/matches/{match_id}/statistiques")
    assert '#4 <span class="player-name">Alice Martin</span>' in page.text
    assert "colonnes non lues" not in page.text or "« nom »" not in page.text
    sheet = client.get(f"/matches/{match_id}/statistiques_joueuses.csv")
    assert "Alice Martin" in sheet.text


def test_coded_timelines_show_the_name_next_to_the_cap():
    from analytics.app_bridge import coding_summary
    from services.unified_timeline import unified_timeline
    merged = _merge("periode,chrono,equipe,joueur,nom,type,issue,video_s\n1,7:00,A,4,Alice Martin,tir,but,12\n"
                    "1,6:00,B,7,,tir,arret,30\n")
    summary = coding_summary(merged)
    assert [(e["joueur"], e["nom"]) for e in summary["timeline"]] == [("4", "Alice Martin"), ("7", "")]
    rows = unified_timeline(coded=summary["timeline"], names={"A": "A", "B": "B"})["rows"]
    assert [r["who"] for r in rows] == ["4 · Alice Martin", "7"]
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / "templates" / "analysis_result_clean_v2.html").read_text(encoding="utf-8")
    assert "{% if e.joueur and e.nom %} · {{e.nom}}{% endif %}" in html


def test_camel_case_player_name_key_is_read():
    merged = _merge("period,gameClock,team,capNumber,playerName,eventType,result\n1,6:00,B,7,Zoe,shot,saved\n")
    assert [(e["joueur"], e["nom"]) for e in load_events(merged)[0]] == [("7", "Zoe")]


def test_zip_lists_the_roster_read_from_files_p2_233():
    import io
    import zipfile
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2233-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    team = f"Equipe {uuid.uuid4().hex[:6]}"
    csv = ("periode,chrono,equipe,joueur,nom,type,issue\n1,7:30,A,10,Chloe,tir,but\n1,7:00,A,4,Alice Martin,tir,arret\n"
           "1,6:55,B,7,,tir,arret\n")
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
                    data={"team_name": team, "category": "Women", "opponent": "B"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    z = client.get(f"/matches/{match_id}/analysis/export.zip")
    assert z.status_code == 200
    archive = zipfile.ZipFile(io.BytesIO(z.content))
    name = next(n for n in archive.namelist() if n.endswith("07_statistiques/effectif_lu.csv"))
    lines = archive.read(name).decode("utf-8-sig").splitlines()
    assert lines == ["equipe,bonnet,nom,source", f"{team},4,Alice Martin,fichier de stats importé",
                     f"{team},10,Chloe,fichier de stats importé"]
    readme = archive.read(next(n for n in archive.namelist() if n.endswith("07_statistiques/README.txt"))).decode()
    assert "effectif_lu.csv : 2 joueuses nommées" in readme
