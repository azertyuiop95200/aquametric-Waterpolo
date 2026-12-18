"""P3-624 : les tableurs calculés du match (« , » + point décimal) ont une variante « Excel FR » (« ; » + virgule
décimale) : Excel en français rangeait toute la ligne en colonne A et lisait « 56.7 » comme une date."""
import csv
import io
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.csv_safe import excel_fr_csv_text


def test_excel_fr_conversion_from_comma_csv():
    text = 'indicateur,"Nîmes, Sète",B\nRéussite au tir %,56.7,40\n=HYPERLINK(1),3,\n'
    out = excel_fr_csv_text(text, ",", ";")
    assert out.startswith('\ufeff')
    rows = list(csv.reader(io.StringIO(out[1:]), delimiter=';'))
    assert rows[0] == ['indicateur', 'Nîmes, Sète', 'B']
    assert rows[1] == ['Réussite au tir %', '56,7', '40']
    assert rows[2][0].startswith("'")           # formule toujours neutralisée
    assert excel_fr_csv_text('a;1.5\n') == '\ufeffa;1,5\n'  # usage P3-619 inchangé


def test_match_stats_routes_offer_excel_variant():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p3624-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    sheet = "equipe,bonnet,buts,tirs,exclusions\nA,4,3,6,1\nA,7,2,3,0\nB,5,1,4,2\n"
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", sheet.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Rivales"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    std = client.get(f"/matches/{match_id}/feuille_equipes.csv")
    assert 'Réussite au tir %,56,' in std.text and std.headers["content-disposition"].endswith('_feuille_equipes.csv"')
    xl = client.get(f"/matches/{match_id}/feuille_equipes.csv?excel=1")
    assert xl.status_code == 200 and xl.headers["content-disposition"].endswith('_feuille_equipes_excel.csv"')
    assert 'Buts;5;1' in xl.text
    for path in ("statistiques_joueuses", "statistiques_equipes", "statistiques_periodes"):
        resp = client.get(f"/matches/{match_id}/{path}.csv?excel=1")
        assert resp.status_code == 200 and resp.text.startswith('\ufeff') and '_excel.csv"' in resp.headers["content-disposition"]
        head = resp.text[1:].splitlines()[0]
        assert ';' in head and ',' not in head
    page = client.get(f"/matches/{match_id}/statistiques").text
    assert f'/matches/{match_id}/statistiques_joueuses.csv?excel=1' in page
    result = client.get(f"/matches/{match_id}/analysis/result").text
    assert f'/matches/{match_id}/statistiques_equipes.csv?excel=1' in result


def test_export_zip_contains_excel_fr_copies():
    import zipfile
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p3624z-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    events = "periode,chrono,equipe,joueur,type,issue\n1,7:30,A,4,tir,but\n1,6:10,A,4,tir,manque\n1,5:00,B,5,tir,but\n"
    r = client.post("/stats/import/new", files=[("files", ("codage.csv", events.encode(), "text/csv"))],
                    data={"team_name": "Granville", "category": "Women", "opponent": "Rivales"}, follow_redirects=False)
    match_id = int(r.headers["location"].split("/")[2])
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{match_id}/analysis/export.zip").content))
    names = z.namelist()
    xl = [n for n in names if "/07_statistiques/excel_fr/" in n]
    assert sorted(n.rsplit("/", 1)[1] for n in xl) == ["statistiques_equipes.csv", "statistiques_joueuses.csv",
                                                       "statistiques_periodes.csv"]
    teams = z.read(next(n for n in xl if n.endswith("equipes.csv"))).decode("utf-8")
    std = z.read(next(n for n in names if n.endswith("07_statistiques/statistiques_equipes.csv"))).decode("utf-8")
    assert teams.startswith("\ufeff") and len(teams.splitlines()) == len(std.splitlines())
    assert "Réussite au tir %;" in teams and ";" not in std
