"""P3-2480 : date du match d'une ligne de titre de classeur stockée en NOMBRE Excel (case au format date, « 45577 »)
non lue — seule une date écrite en texte l'était (P3-2471). Aussi : « Date : » et la date dans deux cases (« Date :,12/10/2024 »
une fois le classeur converti) n'étaient pas reconnues."""
import io
import os
import uuid
import zipfile

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.rules import file_match_date
from analytics.xlsx_import import xlsx_title_date
from tests.test_workbook_team_sheet_with_actions_p2_799 import _xlsx

STYLES = ('<?xml version="1.0" encoding="UTF-8"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/'
          '2006/main"><numFmts count="1"><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/></numFmts><cellXfs count="3">'
          '<xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="164"/></cellXfs></styleSheet>')
ROWS = [["periode", "chrono", "equipe", "joueur", "type", "issue"],
        ["1", "07:00", "A", "4", "tir", "but"], ["1", "06:00", "B", "5", "tir", "arret"]]


def _dated(label, style, serial=45577):
    raw = _xlsx([("Feuil1", [[label, serial]] + ROWS)])
    src, buf = zipfile.ZipFile(io.BytesIO(raw)), io.BytesIO()
    with zipfile.ZipFile(buf, "w") as out:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == "xl/worksheets/sheet1.xml" and style is not None:
                data = data.replace(f'<c r="B1"><v>{serial}</v>'.encode(), f'<c r="B1" s="{style}"><v>{serial}</v>'.encode())
            out.writestr(info, data)
        out.writestr("xl/styles.xml", STYLES)
    return buf.getvalue()


def test_serial_date_cell_read_only_with_date_format():
    import datetime
    assert xlsx_title_date(_dated("Date du match", 1)) == datetime.date(2024, 10, 12)
    assert xlsx_title_date(_dated("Date :", 2)) == datetime.date(2024, 10, 12)
    assert xlsx_title_date(_dated("Date", None)) is None  # nombre sans format date : jamais lu comme une date
    assert xlsx_title_date(_dated("Score", 1)) is None  # pas une case étiquetée « Date »
    assert xlsx_title_date(b"pas un classeur") is None


def test_label_and_date_in_two_cells_of_csv():
    import datetime
    assert file_match_date("Date :,12/10/2024\nperiode,chrono\n") == datetime.date(2024, 10, 12)
    assert file_match_date("Date du match :;12/10/2024\n") == datetime.date(2024, 10, 12)


def test_import_workbook_serial_date_said():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2480-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    r = client.post("/stats/import/new", files=[("files", ("m.xlsx", _dated("Date du match", 1), "application/octet-stream"))],
                    data={"team_name": "Rouen", "category": "Women", "opponent": "Nice"})
    assert r.status_code == 200, r.text
    assert "date écrite dans « m.xlsx » : 12/10/2024, antérieure à juillet 2025" in r.text.replace("&#x27;", "'")
