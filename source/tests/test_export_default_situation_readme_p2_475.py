"""P2-475 : dossier .zip d'un match sans aucune situation de jeu codée — 07_statistiques/README.txt dit que les colonnes
buts_jeu_place / tirs_jeu_place du tableur réunissent tous les tirs hors penalty (convention P1-315), comme le rapport
(P2-474). Avec une situation codée : rien d'ajouté."""
import io
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _readme(csv):
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2475-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", csv.encode(), "text/csv"))],
                    data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{match_id}/analysis/export.zip").content))
    name = next(n for n in z.namelist() if n.endswith("07_statistiques/README.txt"))
    return z.read(name).decode()


def test_readme_explains_default_situation():
    text = _readme("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n1,6:00,B,7,tir,arret\n")
    assert "buts_jeu_place / tirs_jeu_place réunissent tous les tirs hors penalty" in text


def test_readme_silent_when_situations_coded():
    text = _readme("periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,4,tir,but,superiorite\n"
                   "1,6:00,B,7,tir,arret,\n")
    assert "buts_jeu_place / tirs_jeu_place" not in text
