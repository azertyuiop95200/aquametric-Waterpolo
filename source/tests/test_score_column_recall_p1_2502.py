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


def test_points_a_verifier_des_fichiers_rappeles_p1_2504():
    """P1-2504 : « bonnet 4 (équipe A) nommé « Alice » puis « Zoe » — premier nom gardé, à vérifier » : même perte, même rappel."""
    act = ("periode,chrono,equipe,joueur,nom,type,issue\n1,07:00,A,4,Alice,tir,but\n2,06:30,A,4,Zoe,tir,but\n"
           "3,05:00,B,5,Carla,tir,but\n")
    c, mid = _client_match(act)
    page = c.get(f"/matches/{mid}/statistiques").text
    assert 'id="importChecksRecall"' in page and "nommé « Alice » puis « Zoe » — premier nom gardé" in page
    assert c.get(f"/matches/{mid}/statistiques/rapport.html").text.count('id="importChecksRecall"') == 1
    line = next(l for l in _readme(c, mid).splitlines() if "points à vérifier dans les fichiers importés" in l)
    assert line.startswith("evenements_codes.csv — points à vérifier dans les fichiers importés (dit dans "
                           "rapport_statistique.html") and "« Zoe »" in line and line.endswith(".")
    assert 'id="scoreColumnRecall"' not in page  # pas de colonne score : pas d'écart inventé
    # page d'import elle-même : la liste reste dans le bandeau, pas répétée par le rappel
    c2, mid2 = _client_match(act)
    assert 'id="importChecksRecall"' not in c2.get(f"/matches/{mid2}/statistiques?import=1").text


def test_instants_video_retires_rappeles_p2_2507():
    """P2-2507 : « instant vidéo … au-delà de 24 h — lien vidéo retiré, événement gardé » : perdu après la page d'import."""
    act = ("periode,chrono,equipe,joueur,type,issue,video_s\n1,07:00,A,4,tir,but,999999\n2,06:30,B,5,tir,arret,120\n")
    c, mid = _client_match(act)
    page = c.get(f"/matches/{mid}/statistiques").text
    assert 'id="importChecksRecall"' in page and "lien vidéo retiré, événement gardé" in page
    assert "lien vidéo retiré" in _readme(c, mid)
