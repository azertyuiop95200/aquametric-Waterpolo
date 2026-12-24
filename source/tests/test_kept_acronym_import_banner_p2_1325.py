"""P2-1325 : le bandeau d'import dit quels sigles ont été lus avec le choix gardé d'un import précédent (P2-1320) — un choix ancien et
faux doit se voir ; rien n'est dit pour un sigle déclaré à cet import même, ni sans sigle."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

Q1 = 'periode;chrono;equipe;bonnet;action\n1;7:30;LUC;7;but\n1;6:00;Granville;4;but\n'
Q2 = 'periode;chrono;equipe;bonnet;action\n2;5:00;LUC;9;but\n'


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_banner_names_kept_acronyms():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21325-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("q1.csv", Q1.encode(), "text/csv"))], data={
        "team_name": f"Lille {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "Granville",
        "sigles_fichiers": ["LUC=A"]})
    assert r.status_code == 200 and 'id="keptAcronyms"' not in r.text  # déclaré à cet import : rien à rappeler
    mid = int(re.search(r"/matches/(\d+)/", str(r.url)).group(1))
    r = client.post(f"/matches/{mid}/codage/import", files=[("files", ("q2.csv", Q2.encode(), "text/csv"))],
                    data={"mode": "ajouter"})
    assert r.status_code == 200 and "/statistiques" in str(r.url), r.text[:500]
    assert "Sigle lu avec le choix gardé d’un import précédent : LUC = notre équipe" in _text(r.text), _text(r.text)[:1500]
    r = client.post(f"/matches/{mid}/codage/import", files=[("files", ("q2.csv", Q2.encode(), "text/csv"))],
                    data={"mode": "ajouter", "sigles_fichiers": ["LUC=A"]})
    assert 'id="keptAcronyms"' not in r.text
