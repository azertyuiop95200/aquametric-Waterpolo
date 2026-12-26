"""P2-1181 : le tableur par période écrivait « 5 » / « 6 » pour les prolongations (le rapport dit « Prol. 1 / 2 »).
Le numéro reste en colonne « periode » (relu par l'import) ; « libelle_periode » s'ajoute en dernière colonne."""
import csv
import io
import os
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

H = 'Periode,Chrono,Equipe,Bonnet,Action,Issue\n'
CSV = H + '1,7:00,A,5,tir,but\n2,5:00,B,4,tir,but\n3,5:00,B,4,tir,but\n4,5:00,A,4,tir,but\nOT1,2:00,A,7,tir,but\n'


def _import(client, name, content):
    r = client.post("/stats/import/new", files=[("files", (name, content.encode(), "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return r.headers["location"].split("/")[2]


def test_periods_csv_has_label_column_and_still_reimports():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "P", "email": f"p1181-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    mid = _import(client, "m.csv", CSV)
    text = client.get(f"/matches/{mid}/statistiques_periodes.csv").text.lstrip('\ufeff')
    head = text.splitlines()[0].split(',')
    assert head[:3] == ['equipe', 'periode', 'buts'] and head[-1] == 'libelle_periode'
    rows = list(csv.DictReader(io.StringIO(text)))
    ot = [r for r in rows if r['periode'] == '5']
    assert ot and all(r['libelle_periode'] == 'Prol. 1' for r in ot)
    assert {r['libelle_periode'] for r in rows if r['periode'] == '1'} == {'P1'}
    excel = client.get(f"/matches/{mid}/statistiques_periodes.csv?excel=1").content.decode('utf-8-sig')
    assert 'Prol. 1' in excel.splitlines()[-1] or any('Prol. 1' in l for l in excel.splitlines())
    # L'export réimporté reste lu comme un tableau de buts par période et par équipe (P2-491), pas refusé.
    from analytics.app_bridge import _norm_name, _period_team_sheet
    table = [r for r in csv.reader(io.StringIO(text))]
    names = sorted({r['equipe'] for r in rows})
    sheet = _period_team_sheet(table, {_norm_name(n): s for n, s in zip(names, ('A', 'B'))})
    assert sheet is not None and sheet['periodes'][5] in ({'A': 1, 'B': 0}, {'A': 0, 'B': 1})


def test_export_readme_explains_period_columns():
    import io as _io
    import zipfile
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "P", "email": f"p1181z-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    mid = _import(client, "m.csv", CSV)
    z = zipfile.ZipFile(_io.BytesIO(client.get(f"/matches/{mid}/analysis/export.zip").content))
    readme = next(z.read(n).decode() for n in z.namelist() if n.endswith("07_statistiques/README.txt"))
    assert "« libelle_periode » = P1… Prol. 1" in readme
