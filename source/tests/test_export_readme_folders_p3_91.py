"""P3-91 : le sommaire 00_README.txt du ZIP complet décrit chaque dossier réellement présent dans l'archive."""
import io
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from fastapi.testclient import TestClient

from main import app


def test_every_zip_folder_is_described_in_readme():
    client = TestClient(app)
    r = client.post("/register", data={"name": "Zip", "email": f"zip-{uuid.uuid4().hex[:10]}@example.com",
                                       "password": "password123"}, follow_redirects=False)
    assert r.status_code == 303
    csv_text = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n2,5:00,B,7,tir,arret\n"
    r = client.post("/stats/import/new", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv"},
                    files={"files": ("match.csv", csv_text.encode(), "text/csv")}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    archive = client.get(f"/matches/{match_id}/analysis/export.zip")
    assert archive.status_code == 200
    with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
        names = z.namelist()
        readme = z.read(next(n for n in names if n.endswith("/00_README.txt"))).decode("utf-8")
    folders = {n.split("/")[1] for n in names if n.count("/") >= 2}
    assert {"07_rosters", "08_official_context", "07_statistiques"} <= folders
    missing = [f for f in sorted(folders) if f"\n{f} : " not in readme]
    assert not missing, f"dossiers absents du sommaire : {missing}"
    # Les dossiers conditionnels sont décrits comme tels (aucune promesse de contenu).
    assert "08_suivi_video : " in readme and "présent seulement si un suivi a été lancé" in readme
    assert "09_tactique : " in readme and "candidats à vérifier" in readme
