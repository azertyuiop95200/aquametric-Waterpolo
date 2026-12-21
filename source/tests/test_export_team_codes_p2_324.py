"""P2-324 : la colonne « equipe » de evenements_codes.csv / feuille_totaux.csv (export ZIP) vaut A / B — codes internes
gardés pour le réimport — sans que le README de 07_statistiques dise à quelle équipe ils correspondent."""
import io
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def test_readme_maps_team_codes(monkeypatch):
    import services.complete_analysis_runner as complete
    import services.deep_analysis_sequences as sequences
    monkeypatch.setattr(complete, "run_complete_analysis", lambda *a, **kw: None)
    monkeypatch.setattr(sequences, "materialize_deep_sequence_pack", lambda *a, **kw: None)
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2324-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/analysis/url/create", data={
        "team_name": "Granville", "opponent": "Rivales", "video_url": "https://youtu.be/AAAAAAAAAAA",
        "extra_video_urls": "", "input_device": "phone"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    ev = "periode,chrono,equipe,joueur,type,issue\n1,7:30,Granville,4,tir,but\n1,7:00,Rivales,5,tir,arret\n"
    sheet = "equipe,bonnet,buts,tirs\nGranville,4,3,6\nRivales,5,1,4\n"
    for name, text, mode in (("ev.csv", ev, "remplacer"), ("feuille.csv", sheet, "ajouter")):
        client.post(f"/matches/{match_id}/codage/import", files={"files": (name, text.encode(), "text/csv")},
                    data={"mode": mode}, headers={"accept": "application/json"})
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{match_id}/analysis/export.zip").content))
    names = z.namelist()
    read = lambda suffix: z.read(next(n for n in names if n.endswith(suffix))).decode("utf-8-sig")
    teams = {line.split(",")[2] for line in read("07_statistiques/evenements_codes.csv").strip().splitlines()[1:]}
    assert teams == {"A", "B"}
    assert {line.split(",")[0] for line in read("07_statistiques/feuille_totaux.csv").strip().splitlines()[1:]} == {"A", "B"}
    assert "A = Granville, B = Rivales" in read("07_statistiques/README.txt")
