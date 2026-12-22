"""P2-1179 : le menu « Exporter ▾ » de la page Statistiques ne proposait pas le tableur par période (existant, présent
dans l'export .zip et sur la page vidéo) ; les prolongations n'y étaient donc accessibles qu'en tapant l'adresse."""
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

H = 'Periode,Chrono,Equipe,Bonnet,Action,Issue\n'
CSV = H + '1,7:00,A,5,tir,but\n2,5:00,B,4,tir,but\nOT1,2:00,A,7,tir,but\n'


def test_stats_page_links_periods_csv():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "P", "email": f"p1179-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", CSV.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    html = client.get(r.headers["location"]).text
    mid = r.headers["location"].split("/")[2]
    assert f'href="/matches/{mid}/statistiques_periodes.csv">Tableur par période<' in html
    assert f'href="/matches/{mid}/statistiques_periodes.csv?excel=1">' in html
    lines = client.get(f"/matches/{mid}/statistiques_periodes.csv").text.splitlines()
    assert lines[0].lstrip('\ufeff').startswith('equipe,periode,buts')
    assert any(l.startswith('Lyon,5,1,') for l in lines)  # prolongation 1 = période 5
