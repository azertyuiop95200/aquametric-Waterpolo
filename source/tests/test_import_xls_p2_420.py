"""P2-420 : classeur Excel 97-2003 (.xls, format binaire BIFF) importé comme fichier de stats.

Avant : tout .xls était refusé (« enregistre-le en .xlsx ou CSV »), alors que les feuilles de table de marque, de
fédération et les vieux modèles de club sont souvent encore en .xls. Les fichiers de ``tests/data_xls`` ont été
écrits par xlwt (format BIFF8 d'Excel 97) : vraies cases au format heure, feuille masquée, ligne de titre."""
import os
import uuid
from pathlib import Path

import pytest

pytest.importorskip("xlrd")

from analytics.app_bridge import merge_csv_files, period_from_name  # noqa: E402
from analytics.xlsx_import import is_workbook, is_xls, xlsx_sheets  # noqa: E402

DATA = Path(__file__).parent / "data_xls"


def _raw(name):
    return (DATA / name).read_bytes()


def test_xls_every_visible_sheet_read_hidden_sheet_skipped():
    hidden = []
    sheets = xlsx_sheets(_raw("match_97.xls"), hidden=hidden)
    assert [n for n, _ in sheets] == ["Q1", "Q2"]
    assert hidden == ["Exemple"]  # feuille d'exemple masquée : jamais comptée comme un but du match
    q1 = sheets[0][1].splitlines()
    assert q1[1] == "1,07:30,A,7 Léa Hébert,tir,but"  # case heure Excel (fraction de jour) -> mm:ss
    assert is_xls(_raw("match_97.xls")) and is_workbook(_raw("match_97.xls"))


def test_xls_events_merged_like_xlsx():
    _, parsed, errors, _ = merge_csv_files([("match_97.xls", _raw("match_97.xls"))])
    assert len(errors) == 1 and "Exemple : feuille masquée non lue" in errors[0]  # signalée, comme en .xlsx
    shots = [(e["periode"], e["equipe"], e["joueur"], e["issue"]) for e in parsed if e["type"] == "tir"]
    assert shots == [(1, "A", "7", "but"), (1, "B", "3", "arret"), (2, "B", "3", "hors_cadre"), (2, "A", "7", "but")]
    assert {e.get("nom") for e in parsed} == {"Léa Hébert", "Zoé Müller", "Chloé Garçon"}
    assert not any(e["joueur"] == "99" for e in parsed)


def test_xls_title_row_and_hours_minutes_cell():
    # « 0:05 » tapé dans une case h:mm = 5 s restantes (P1-111), comme pour .xlsx ; ligne de titre sautée.
    _, parsed, errors, _ = merge_csv_files([("titre_hmm.xls", _raw("titre_hmm.xls"))])
    assert not errors, errors
    assert [(e["periode"], e["chrono"], e["joueur"], e["issue"]) for e in parsed] == [
        (1, 5.0, "7", "but"), (2, 435.0, "3", "arret")]


def test_xls_period_from_file_name():
    assert period_from_name("Q3.xls") == "3"


def test_damaged_xls_is_a_readable_error_not_a_crash():
    raw = bytearray(_raw("match_97.xls"))
    raw[600:4000] = b"\xff" * 3400
    with pytest.raises(ValueError, match="illisible"):
        xlsx_sheets(bytes(raw))


def test_password_protected_workbook_explained():
    # Un .xlsx chiffré est un conteneur OLE2 contenant « EncryptedPackage » : le dire au lieu de « illisible ».
    raw = bytearray(_raw("match_97.xls"))
    raw[1024:1024 + 34] = "EncryptedPackage".encode("utf-16-le") + b"\x00\x00"
    with pytest.raises(ValueError, match="mot de passe"):
        xlsx_sheets(bytes(raw))


@pytest.fixture()
def client_match():
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2420-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.csv", b"periode,chrono,equipe,joueur,type,issue\n"
                                                           b"1,5:00,A,3,tir,but\n", "text/csv"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return client, int(r.headers["location"].split("/")[2])


def test_xls_through_import_route_with_box_score(client_match):
    client, match_id = client_match
    r = client.post(f"/matches/{match_id}/codage/import", headers={"accept": "application/json"},
                    files=[("files", ("match_97.xls", _raw("match_97.xls"), "application/vnd.ms-excel")),
                           ("files", ("totaux_97.xls", _raw("totaux_97.xls"), "application/vnd.ms-excel"))],
                    data={"mode": "remplacer"})
    assert r.status_code == 200, r.text
    assert r.json()["evenements"] == 5 and r.json()["feuille_joueuses"] == 2
    page = client.get(f"/matches/{match_id}/statistiques").text
    assert "Hébert" in page and "Müller" in page


def test_new_match_from_xls(client_match):
    client, _ = client_match
    r = client.post("/stats/import/new", files=[("files", ("match_97.xls", _raw("match_97.xls"),
                                                           "application/vnd.ms-excel"))],
                    data={"team_name": "Lyon", "category": "Women", "opponent": "Nice"}, follow_redirects=False)
    assert r.status_code == 303, r.text


def test_text_export_named_xls_is_read_as_tsv(client_match):
    # Beaucoup de sites exportent un texte tabulé nommé « .xls » : il est lu comme un CSV.
    client, match_id = client_match
    text = "periode\tchrono\tequipe\tjoueur\ttype\tissue\n1\t6:00\tA\t4\ttir\tbut\n".encode("cp1252")
    r = client.post(f"/matches/{match_id}/codage/import", headers={"accept": "application/json"},
                    files=[("files", ("export.xls", text, "application/vnd.ms-excel"))], data={"mode": "remplacer"})
    assert r.status_code == 200, r.text
    assert r.json()["evenements"] == 1


@pytest.mark.parametrize("raw", [b"<html><body><p>Session expiree</p></body></html>",  # tableau HTML : P2-421
                                 b'<?xml version="1.0"?>\n<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet">',
                                 b"\xd0\xcf\x11\xe0", b"\x01\x02\x00\x00garbage"])
def test_html_xml_or_binary_xls_explained(client_match, raw):
    client, match_id = client_match
    r = client.post(f"/matches/{match_id}/codage/import", headers={"accept": "application/json"},
                    files=[("files", ("export.xls", raw, "application/vnd.ms-excel"))], data={"mode": "remplacer"})
    assert r.status_code == 400 and ".xlsx" in r.text and "CSV" in r.text


def test_forms_accept_xls(client_match):
    client, match_id = client_match
    page = client.get(f"/matches/{match_id}/codage").text
    assert ".ods,.xls,application/json" in page and "application/vnd.ms-excel" in page
