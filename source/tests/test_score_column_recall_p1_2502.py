"""P1-2502 (sonde 690) : fichier d'actions dont la colonne « score » contredit les buts codés (« 3-0 » écrit, 2-0 codé) : l'écart
n'était dit qu'une fois, sur la page d'import (P1-53) ; la page Statistiques rouverte, rapport_statistique.html et le README
du dossier .zip n'en disaient plus rien. Maintenant rappelé tant que le codage est celui de cet import."""
import io
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

ACT = ("periode,chrono,equipe,joueur,type,issue,score\n1,07:00,A,4,tir,but,1-0\n2,06:30,A,7,tir,but,3-0\n"
       "3,05:00,B,5,tir,but,3-1\n")
OK = ("periode,chrono,equipe,joueur,type,issue,score\n1,07:00,A,4,tir,but,1-0\n2,06:30,A,7,tir,but,2-0\n"
      "3,05:00,B,5,tir,but,2-1\n")


def _client_match(text):
    from fastapi.testclient import TestClient
    from main import app
    c = TestClient(app)
    c.post("/register", data={"name": "Coach", "email": f"p2502-{uuid.uuid4().hex[:10]}@example.com",
                              "password": "password123"})
    r = c.post("/stats/import/new", files=[("files", ("actions.csv", text.encode(), "text/csv"))],
               data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return c, int(r.headers["location"].split("/")[2])


def _readme(c, mid):
    z = zipfile.ZipFile(io.BytesIO(c.get(f"/matches/{mid}/analysis/export.zip").content))
    return z.read([n for n in z.namelist() if n.endswith("07_statistiques/README.txt")][0]).decode()


def test_ecart_colonne_score_rappele_sur_la_page_le_rapport_et_le_readme():
    c, mid = _client_match(ACT)
    page = c.get(f"/matches/{mid}/statistiques").text
    assert 'id="scoreColumnRecall"' in page
    assert "colonne score : P2 06:30 « 3-0 » dans le fichier, buts codés 2-0" in page
    report = c.get(f"/matches/{mid}/statistiques/rapport.html").text
    assert report.count('id="scoreColumnRecall"') == 1
    line = next(l for l in _readme(c, mid).splitlines() if "colonne score du fichier importé" in l)
    assert line.startswith("evenements_codes.csv : colonne score du fichier importé différente des buts codés, à vérifier")
    assert "P2 06:30 « 3-0 » dans le fichier, buts codés 2-0" in line and line.endswith(".")


def test_rien_si_la_colonne_concorde_ou_si_le_codage_a_change():
    c, mid = _client_match(OK)
    assert 'id="scoreColumnRecall"' not in c.get(f"/matches/{mid}/statistiques").text
    assert "colonne score du fichier importé" not in _readme(c, mid)
    c, mid = _client_match(ACT)
    r = c.post(f"/matches/{mid}/codage/import", files=[("files", ("actions.csv", OK.encode(), "text/csv"))],
               follow_redirects=False)
    assert r.status_code == 303, r.text
    assert 'id="scoreColumnRecall"' not in c.get(f"/matches/{mid}/statistiques").text
