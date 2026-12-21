"""Import de feuilles Excel (.xlsx) d'événements (P2-7). Test pur, sans base."""
import datetime as dt
import io
import zipfile

import pytest

from analytics.app_bridge import merge_csv_files
from analytics.xlsx_import import is_xlsx, xlsx_to_csv

def _book(rows, time_cols=()):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            if cell.column - 1 in time_cols and isinstance(cell.value, (dt.time, dt.timedelta)):
                cell.number_format = "hh:mm" if cell.column - 1 == 1 else "[h]:mm:ss"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_text_and_numeric_cells_become_csv_rows():
    raw = _book([["Periode", "Chrono", "Equipe", "Joueur", "Type", "Issue", "video_s"],
                 [1, "07:00", "A", 4, "tir", "but", 95],
                 [2, "05:30", "b", 7, "tir", "arret", None]])
    assert is_xlsx(raw) and not is_xlsx(b"periode,chrono")
    text = xlsx_to_csv(raw)
    assert text.splitlines()[0] == "periode,chrono,equipe,joueur,type,issue,video_s"
    assert text.splitlines()[1] == "1,07:00,A,4,tir,but,95"
    _, parsed, errors, _ = merge_csv_files([("feuille.xlsx", raw)])
    assert errors == [] and len(parsed) == 2 and parsed[0]["video_s"] == 95.0


def test_excel_time_cells_are_read_as_match_clock():
    # « 07:00 » tapé dans Excel est stocké 7 h 00 : ramené à 7 min (une période dure 8 min) ;
    # 0:05:30 est déjà 5 min 30 ; video_s au format heure 0:01:35 -> 95 s.
    raw = _book([["periode", "chrono", "equipe", "type", "issue", "video_s"],
                 [1, dt.time(7, 0), "A", "tir", "but", dt.time(0, 1, 35)],
                 [1, dt.time(0, 5, 30), "B", "tir", "but", None]], time_cols=(1, 5))
    rows = xlsx_to_csv(raw).splitlines()
    assert rows[1].startswith("1,07:00,A,tir,but,95") and rows[2].startswith("1,05:30,B")
    _, parsed, errors, _ = merge_csv_files([("q1.xlsx", raw)])
    assert errors == [] and [e["chrono"] for e in parsed] == [420.0, 330.0]


def test_impossible_clock_is_rejected_not_invented():
    raw = _book([["periode", "chrono", "equipe", "type", "issue"],
                 [1, dt.time(9, 30), "A", "tir", "but"]], time_cols=(1,))
    _, parsed, errors, _ = merge_csv_files([("x.xlsx", raw), ("ok.csv", "periode,chrono,equipe,type,issue\n1,6:00,A,tir,but\n")])
    assert len(parsed) == 1 and any("x.xlsx" in e and "chrono" in e for e in errors)


def test_broken_or_empty_workbook_reports_an_error():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("hello.txt", "x")
    _, parsed, errors, _ = merge_csv_files([("vide.xlsx", buf.getvalue()),
                                            ("ok.csv", "periode,chrono,equipe,type,issue\n1,6:00,A,tir,but\n")])
    assert len(parsed) == 1 and errors and errors[0].startswith("vide.xlsx")
    with pytest.raises(ValueError):
        xlsx_to_csv(b"PK\x03\x04garbage")


def test_minimal_handwritten_workbook_without_openpyxl():
    m = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    sheet = (f'<worksheet {m}><sheetData>'
             '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c>'
             '<c r="D1" t="s"><v>3</v></c><c r="E1" t="s"><v>4</v></c></row>'
             '<row r="2"><c r="A2"><v>1</v></c><c r="B2" t="inlineStr"><is><t>06:00</t></is></c>'
             '<c r="C2" t="inlineStr"><is><t>A</t></is></c><c r="D2" t="inlineStr"><is><t>tir</t></is></c>'
             '<c r="E2" t="inlineStr"><is><t>but</t></is></c></row></sheetData></worksheet>')
    strings = f'<sst {m}>' + "".join(f"<si><t>{h}</t></si>" for h in ("periode", "chrono", "equipe", "type", "issue")) + "</sst>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet)
        z.writestr("xl/sharedStrings.xml", strings)
    assert xlsx_to_csv(buf.getvalue()) == "periode,chrono,equipe,type,issue\n1,06:00,A,tir,but\n"


def test_title_rows_and_clock_header_synonym_in_excel():
    # P2-49 : titre au-dessus de l'en-tête, colonne « Clock » au format heure (lue 7 h 00 par Excel).
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Feuille de match Granville - Nice"])
    ws.append([])
    ws.append(["Quarter", "Clock", "Team", "Cap", "Action", "Result"])
    ws.append([1, dt.time(7, 0), "A", 4, "shot", "goal"])
    ws.cell(row=4, column=2).number_format = "hh:mm"
    buf = io.BytesIO()
    wb.save(buf)
    _, parsed, errors, _ = merge_csv_files([("titre.xlsx", buf.getvalue())])
    assert not errors, errors
    assert [(e['periode'], e['chrono'], e['issue']) for e in parsed] == [(1, 420, 'but')]


def test_hours_minutes_cell_without_seconds_is_read_as_displayed_clock():
    """P1-111 : « 0:05 » tapé dans Excel = 0 h 05 affiché « 00:05 » ; c'était lu 5 min restantes au lieu de 5 s."""
    raw = _book([["periode", "chrono", "equipe", "type", "issue"],
                 [1, dt.time(0, 5), "A", "tir", "but"],
                 [1, dt.time(0, 45), "B", "tir", "arret"],
                 [2, dt.time(7, 0), "A", "tir", "but"],
                 [2, dt.time(0, 5, 30), "B", "tir", "but"]], time_cols=(1,))  # colonne chrono au format « hh:mm »
    rows = xlsx_to_csv(raw).splitlines()
    assert [r.split(",")[1] for r in rows[1:]] == ["00:05", "00:45", "07:00", "05:30"]
    _, parsed, errors, _ = merge_csv_files([("q.xlsx", raw)])
    assert errors == [] and sorted(e["chrono"] for e in parsed) == [5.0, 45.0, 330.0, 420.0]


def test_hours_minutes_seconds_cell_keeps_excel_reading():
    """Une cellule affichée h:mm:ss « 0:05:00 » reste 5 min (seul l'affichage sans secondes est réinterprété)."""
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["periode", "chrono", "equipe", "type", "issue"])
    ws.append([1, dt.time(0, 5, 0), "A", "tir", "but"])
    ws["B2"].number_format = "h:mm:ss"
    buf = io.BytesIO()
    wb.save(buf)
    assert xlsx_to_csv(buf.getvalue()).splitlines()[1].split(",")[1] == "05:00"
