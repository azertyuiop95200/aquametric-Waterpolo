"""P2-421 : « Exporter vers Excel » de nombreux sites écrit une page HTML nommée « .xls ».

Avant (P2-420) : refusée avec la marche à suivre ; avant P2-420, tout .xls l'était. Les tableaux de la page sont
lus comme les feuilles d'un classeur (même conversion, mêmes validations, rien d'inventé)."""
import os
import uuid

import pytest

from analytics.app_bridge import merge_csv_files
from analytics.xlsx_import import html_sheets, is_html_table, is_workbook

PAGE = """<html><head><meta http-equiv="Content-Type" content="text/html; charset={cs}"></head><body>
<table><caption>Feuille de match</caption>
<tr><th colspan="6">Lyon - Nice, 14/12/2026</th></tr>
<tr><th>Période</th><th>Chrono</th><th>Équipe</th><th>Joueur</th><th>Type</th><th>Issue</th></tr>
<tr><td>1</td><td>07:30</td><td>A</td><td>7 Léa Hébert</td><td>tir</td><td>but</td></tr>
<tr><td>1</td><td>06:10</td><td>B</td><td>3 Zoé Müller</td><td>tir</td><td>arrêt</td></tr>
<tr><td>2</td><td>04:00</td><td>B</td><td>3 Zoé
    Müller</td><td>tir</td><td>à côté</td></tr>
</table></body></html>"""


@pytest.mark.parametrize("charset", ["windows-1252", "utf-8"])
def test_html_export_read_with_declared_charset(charset):
    raw = PAGE.format(cs=charset).encode("cp1252" if charset == "windows-1252" else "utf-8")
    assert is_html_table(raw) and is_workbook(raw)
    _, parsed, errors, _ = merge_csv_files([("export.xls", raw)])
    assert not errors, errors
    assert [(e["periode"], e["equipe"], e["joueur"], e["issue"]) for e in parsed] == [
        (1, "A", "7", "but"), (1, "B", "3", "arret"), (2, "B", "3", "hors_cadre")]
    assert {e["nom"] for e in parsed} == {"Léa Hébert", "Zoé Müller"}  # retour à la ligne dans la case = espace


def test_html_without_charset_uses_byte_detection():
    raw = PAGE.replace('<meta http-equiv="Content-Type" content="text/html; charset={cs}">', "").encode("cp1252")
    _, parsed, errors, _ = merge_csv_files([("export.xls", raw)])
    assert not errors and len(parsed) == 3 and parsed[0]["nom"] == "Léa Hébert"


def test_several_tables_are_several_sheets_layout_table_read_once():
    inner = ("<table><tr><th>Periode</th><th>Chrono</th><th>Equipe</th><th>Joueur</th><th>Type</th><th>Issue</th></tr>"
             "<tr><td>{p}</td><td>5:00</td><td>A</td><td>4</td><td>tir</td><td>but</td></tr></table>")
    raw = ("<html><body><table><tr><td>" + inner.format(p=1) + "</td></tr></table>" + inner.format(p=2)
           + "</body></html>").encode()
    sheets = html_sheets(raw)
    assert [n for n, _ in sheets] == ["Tableau 1", "Tableau 2"]
    _, parsed, errors, _ = merge_csv_files([("export.xls", raw)])
    assert not errors and [e["periode"] for e in parsed] == [1, 2]


def test_text_and_csv_never_taken_for_html():
    assert not is_html_table(b"periode,chrono,equipe,joueur,type,issue,note\n1,5:00,A,4,tir,but,<table><tr>\n")
    assert not is_html_table(b"<html><body><p>Erreur 404</p></body></html>")


def test_page_without_table_still_explained():
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2421-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("export.xls", PAGE.format(cs="utf-8").encode(),
                                                           "application/vnd.ms-excel"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    page = client.get(f"/matches/{match_id}/statistiques").text
    assert "Hébert" in page
    r = client.post(f"/matches/{match_id}/codage/import", headers={"accept": "application/json"},
                    files=[("files", ("export.xls", b"<html><body>Session expiree</body></html>",
                                      "application/vnd.ms-excel"))], data={"mode": "remplacer"})
    assert r.status_code == 400 and ".xlsx" in r.text and "CSV" in r.text
