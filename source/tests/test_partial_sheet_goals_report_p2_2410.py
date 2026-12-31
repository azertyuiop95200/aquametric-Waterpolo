"""P2-2410 (sonde du passage 681) : feuilles par joueuse « Q1.csv » + « Q2.csv » seulement (feuille partielle, totaux de « Q1.csv »,
P1-1090). Le rapport statistique dit les buts de chaque feuille reçue (P2-2380), mais la page résultat et le rapport exporté
(report.html, aussi dans l'export ZIP) ne montraient que les totaux de « Q1.csv » : la feuille « Q2.csv » importée n'y apparaissait nulle part."""
import io
import uuid
import zipfile

from tests.test_partial_sheet_exports_p1_2400 import Q1, Q2

LINE = "Buts par feuille reçue"


def _match(client):
    files = [("files", ("Q1.csv", Q1.encode(), "text/csv")), ("files", ("Q2.csv", Q2.encode(), "text/csv"))]
    r = client.post("/stats/import/new", files=files,
                    data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:5]}", "category": "Women"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("/matches/")[1].split("/")[0])


def test_rapport_et_page_resultat_disent_les_buts_de_chaque_feuille_recue():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    mid = _match(client)
    for path in (f"/matches/{mid}/analysis/report.html", f"/matches/{mid}/analysis/result"):
        text = client.get(path).text
        assert 'id="boxPartialGoals"' in text and LINE in text, path
        assert "Q2.csv" in text and "total des périodes reçues (P1, P2)" in text, path
    zf = zipfile.ZipFile(io.BytesIO(client.get(f"/matches/{mid}/analysis/export.zip").content))
    report = zf.read(next(n for n in zf.namelist() if n.endswith("01_report/report.html"))).decode()
    assert LINE in report and "Q2.csv" in report


def test_feuille_du_match_entier_sans_ligne_par_feuille():
    from tests.test_agent_import_pipeline import _client
    client = _client()
    r = client.post("/stats/import/new", files=[("files", ("feuille.csv", Q1.encode(), "text/csv"))],
                    data={"team_name": "Granville", "opponent": f"Lille {uuid.uuid4().hex[:5]}", "category": "Women"},
                    follow_redirects=False)
    mid = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    assert 'id="boxPartialGoals"' not in client.get(f"/matches/{mid}/analysis/report.html").text
