"""P1-806 : vidéo + fichiers de stats PAR PÉRIODE dans le même formulaire (« Importer et analyser » → POST /matches) :
la période déclarée de chaque fichier (``periodes_fichiers``) et la case « joueuse absente = 0 » étaient envoyées par la
page mais ignorées par la route (seul /stats/import/new les lisait) : 4 feuilles de période prises pour la feuille du
match, sans un mot. Même lecture maintenant dans les deux parcours."""
import csv
import html as H
import io
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _c(rows):
    b = io.StringIO()
    csv.writer(b).writerows(rows)
    return b.getvalue().encode()


def _box(goals, late=False):
    rows = [["Equipe", "Bonnet", "Nom", "Buts", "Tirs"], ["Rouen", 4, "Dupont", goals, goals + 1], ["Nice", 7, "Durand", 0, 1]]
    return _c(rows + ([["Rouen", 9, "Petit", 1, 1]] if late else []))


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "C", "email": f"p1806-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _post(client, url, files, **data):
    r = client.post(url, files=files, data={"team_name": "Rouen", "category": "Women", "opponent": "Nice", **data},
                    follow_redirects=False)
    return r


def _section(client, response):
    assert response.status_code == 303, response.text[:1500]
    mid = response.headers["location"].split("/matches/")[1].split("/")[0]
    page = H.unescape(client.get(f"/matches/{mid}/statistiques").text)
    section = page[page.index("Feuille de match importée"):]
    return " ".join(section[:section.index("</section>")].split())


FILES = [("files", (f"feuille_{q}.csv", _box(q), "text/csv")) for q in range(1, 5)]
DECLARED = [f"feuille_{q}.csv={q}" for q in range(1, 5)]


def test_declared_periods_summed_when_match_created_with_the_video_form():
    client = _client()
    got = _section(client, _post(client, "/matches", FILES, periodes_fichiers=DECLARED))
    assert got == _section(client, _post(client, "/stats/import/new", FILES, periodes_fichiers=DECLARED))
    assert "Rouen 71 % (10/14)" in got  # 1+2+3+4 buts, 2+3+4+5 tirs


def test_absent_player_choice_also_read():
    files = FILES[:3] + [("files", ("feuille_4.csv", _box(4, late=True), "text/csv"))]
    client = _client()
    got = _section(client, _post(client, "/matches", files, periodes_fichiers=DECLARED, periodes_absentes_zero="1"))
    ref = _section(client, _post(client, "/stats/import/new", files, periodes_fichiers=DECLARED, periodes_absentes_zero="1"))
    assert got == ref and "Rouen 73 % (11/15)" in got


def test_unreadable_declaration_refused_before_creating_the_match():
    client = _client()
    r = _post(client, "/matches", FILES, periodes_fichiers=["feuille_1.csv=12"])
    assert r.status_code == 400 and "période déclarée" in r.text
    r = _post(client, "/matches", FILES, periodes_absentes_zero="peut-être")
    assert r.status_code == 400
