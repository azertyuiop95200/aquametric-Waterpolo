"""P2-335 : classeurs LibreOffice (.ods) et Excel avec macros (.xlsm) lus comme un .xlsx."""
import io
import zipfile
from xml.sax.saxutils import escape

import pytest

from analytics.app_bridge import merge_csv_files
from analytics.xlsx_import import is_ods, ods_sheets, xlsx_sheets

from tests.test_analytics_xlsx_sheets import HEAD, _workbook

NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
      'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
      'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"')


def _ods_cell(value, repeat=1):
    rep = f' table:number-columns-repeated="{repeat}"' if repeat > 1 else ""
    if value is None:
        return f"<table:table-cell{rep}/>"
    if isinstance(value, tuple):  # ("time", "PT00H05M30S", "05:30") : case heure LibreOffice
        _, iso, shown = value
        return (f'<table:table-cell office:value-type="time" office:time-value="{iso}"{rep}>'
                f"<text:p>{shown}</text:p></table:table-cell>")
    if isinstance(value, (int, float)):
        return (f'<table:table-cell office:value-type="float" office:value="{value}"{rep}>'
                f"<text:p>{value}</text:p></table:table-cell>")
    return f'<table:table-cell office:value-type="string"{rep}><text:p>{escape(str(value))}</text:p></table:table-cell>'


def _ods(sheets, trailing_empty_rows=1048000):
    """Classeur .ods minimal écrit à la main, avec la ligne vide répétée qu'écrit LibreOffice en fin de feuille."""
    body = ""
    for name, rows in sheets:
        xml_rows = "".join("<table:table-row>" + "".join(_ods_cell(v) for v in row) + _ods_cell(None, 1000)
                           + "</table:table-row>" for row in rows)
        xml_rows += (f'<table:table-row table:number-rows-repeated="{trailing_empty_rows}">'
                     f'{_ods_cell(None, 1024)}</table:table-row>')
        body += f'<table:table table:name="{escape(name)}">{xml_rows}</table:table>'
    content = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {NS}><office:body>'
               f"<office:spreadsheet>{body}</office:spreadsheet></office:body></office:document-content>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument.spreadsheet")
        z.writestr("content.xml", content, compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def test_ods_one_sheet_per_period_is_read_like_xlsx():
    raw = _ods([("Infos", [["Match", "Granville - Nice"]]),
                ("Q1", [HEAD, [1, "7:00", "A", 4, "tir", "but"]]),
                ("Q2", [HEAD, [2, ("time", "PT00H06M00S", "06:00"), "B", 7, "tir", "but"],
                        [2, ("time", "PT00H03M15S", "03:15"), "A", 4, "tir", "arret"]]),
                ("Vide", [])])
    assert is_ods(raw) and not is_ods(_workbook([("Q1", [HEAD])]))
    assert [n for n, _ in xlsx_sheets(raw)] == ["Infos", "Q1", "Q2"]
    _, parsed, errors, _ = merge_csv_files([("match.ods", raw)])
    assert [(e["periode"], e["equipe"], e["joueur"], e["issue"]) for e in parsed] == [
        (1, "A", "4", "but"), (2, "B", "7", "but"), (2, "A", "4", "arret")]
    # Heures LibreOffice (durée ISO) relues comme le chrono saisi, jamais la fraction de jour brute.
    assert sorted(e["chrono"] for e in parsed) == [195, 360, 420]


def test_ods_repeated_rows_and_columns_are_expanded_only_when_filled():
    raw = _ods([("Feuille1", [HEAD, [1, "5:00", "A", 3, "tir", "but"]])])
    (name, text), = ods_sheets(raw)
    lines = text.strip().split("\n")
    assert name == "Feuille1" and len(lines) == 2  # pas un million de lignes vides
    assert lines[1] == "1,5:00,A,3,tir,but"
    # Une même valeur répétée sur plusieurs colonnes est bien développée.
    content = (f'<?xml version="1.0"?><office:document-content {NS}><office:body><office:spreadsheet>'
               '<table:table table:name="T"><table:table-row>'
               + "".join(_ods_cell(h) for h in HEAD) + '</table:table-row>'
               '<table:table-row table:number-rows-repeated="2">' + _ods_cell(1) + _ods_cell("7:00")
               + _ods_cell("A") + _ods_cell(5) + _ods_cell("tir") + _ods_cell("arret") + "</table:table-row>"
               '<table:table-row>' + _ods_cell(2, repeat=1) + _ods_cell("x", repeat=3) + "</table:table-row>"
               "</table:table></office:spreadsheet></office:body></office:document-content>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        z.writestr("content.xml", content)
    rows = ods_sheets(buf.getvalue())[0][1].strip().split("\n")
    assert rows[1:] == ["1,7:00,A,5,tir,arret", "1,7:00,A,5,tir,arret", "2,x,x,x,,"]


def test_ods_errors_are_clear():
    with pytest.raises(ValueError, match="vide"):
        ods_sheets(_ods([("Vide", [])]))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        z.writestr("content.xml", "<pas du xml")
    with pytest.raises(ValueError, match=".ods illisible"):
        ods_sheets(buf.getvalue())


# --- route d'import ------------------------------------------------------------------------------------------------

from tests.test_match_stats import client  # noqa: E402,F401  (fixture partagée)


def test_route_imports_ods_and_xlsm(client):  # noqa: F811
    ods = _ods([("Q1", [HEAD, [1, "7:00", "A", 4, "tir", "but"], [1, "6:00", "B", 9, "tir", "but"]])])
    r = client.post("/matches/1/codage/import", headers={"accept": "application/json"}, data={"mode": "remplacer"},
                    files=[("files", ("match.ods", ods, "application/vnd.oasis.opendocument.spreadsheet"))])
    assert r.status_code == 200, r.text
    assert r.json()["evenements"] == 2
    xlsm = _workbook([("Q1", [HEAD, [1, "7:00", "A", 4, "tir", "but"]])])
    r = client.post("/matches/1/codage/import", headers={"accept": "application/json"}, data={"mode": "remplacer"},
                    files=[("files", ("match.xlsm", xlsm, "application/vnd.ms-excel.sheet.macroEnabled.12"))])
    assert r.status_code == 200, r.text
    assert r.json()["evenements"] == 1


def test_route_still_explains_unread_formats(client):  # noqa: F811
    for name in ("match.xls", "match.xlsb", "match.numbers"):
        r = client.post("/matches/1/codage/import", headers={"accept": "application/json"},
                        files=[("files", (name, b"\xd0\xcf\x11\xe0", "application/octet-stream"))])
        assert r.status_code == 400 and ".xlsx" in r.text and "CSV" in r.text
    # Un faux .ods (fichier renommé) : marche à suivre, pas une erreur obscure.
    r = client.post("/matches/1/codage/import", headers={"accept": "application/json"},
                    files=[("files", ("match.ods", b"periode,chrono\n", "application/octet-stream"))])
    assert r.status_code == 400 and "LibreOffice" in r.json()["detail"]


def test_forms_accept_ods_and_xlsm(client):  # noqa: F811
    page = client.get("/matches/1/codage").text
    assert ".json,.xlsm,.ods," in page and "LibreOffice .ods" in page
