"""P1-95 : cellules Excel sans référence « r » (attribut facultatif, omis par certains générateurs).

Avant : toutes les cellules d'une ligne tombaient en colonne A et s'écrasaient — feuille entièrement rejetée.
"""
import io
import zipfile

from analytics.app_bridge import merge_csv_files
from analytics.xlsx_import import xlsx_to_csv

M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _row(values, with_refs):
    cells = []
    for i, v in enumerate(values):
        ref = f' r="{chr(65 + i)}1"' if with_refs else ""
        if isinstance(v, str):
            cells.append(f'<c{ref} t="inlineStr"><is><t>{v}</t></is></c>')
        else:
            cells.append(f'<c{ref}><v>{v}</v></c>')
    return "<row>" + "".join(cells) + "</row>"


def _book(rows, with_refs=False):
    sheet = f'<worksheet xmlns="{M}"><sheetData>' + "".join(_row(r, with_refs) for r in rows) + "</sheetData></worksheet>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


ROWS = [["periode", "chrono", "equipe", "joueur", "type", "issue"],
        [1, "07:00", "A", 4, "tir", "but"],
        [2, "05:30", "B", 7, "tir", "arret"]]


def test_cells_without_reference_follow_each_other():
    text = xlsx_to_csv(_book(ROWS))
    assert text.splitlines() == ["periode,chrono,equipe,joueur,type,issue", "1,07:00,A,4,tir,but", "2,05:30,B,7,tir,arret"]
    _, parsed, errors, _ = merge_csv_files([("sans_ref.xlsx", _book(ROWS))])
    assert errors == [] and len(parsed) == 2


def test_cells_with_reference_unchanged_and_gap_kept():
    assert xlsx_to_csv(_book(ROWS, with_refs=True)) == xlsx_to_csv(_book(ROWS))
    sheet = (f'<worksheet xmlns="{M}"><sheetData><row><c r="A1"><v>1</v></c><c r="C1"><v>3</v></c><c><v>4</v></c></row>'
             "</sheetData></worksheet>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    assert xlsx_to_csv(buf.getvalue()).splitlines()[0] == "1,,3,4"
