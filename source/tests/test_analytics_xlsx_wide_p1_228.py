"""P1-228 : colonnes Excel au-delà de la 40e retirées sans le dire (joueuse, issue perdues).

Maintenant : lues jusqu'à la 100e ; un en-tête au-delà fait refuser la feuille avec l'explication (jamais perdu en silence).
"""
import io
import zipfile

import pytest

from analytics.app_bridge import merge_csv_files
from analytics.xlsx_import import MAX_COLS, xlsx_to_csv

M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _row(values):
    cells = []
    for v in values:
        if v == "":
            cells.append("<c/>")
        elif isinstance(v, str):
            cells.append(f'<c t="inlineStr"><is><t>{v}</t></is></c>')
        else:
            cells.append(f"<c><v>{v}</v></c>")
    return "<row>" + "".join(cells) + "</row>"


def _book(rows):
    sheet = f'<worksheet xmlns="{M}"><sheetData>' + "".join(_row(r) for r in rows) + "</sheetData></worksheet>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


def _wide(pad):
    head = ["periode", "chrono", "equipe", "type"] + [f"info{i}" for i in range(pad)] + ["joueur", "issue"]
    data = [1, "07:00", "A", "tir"] + [""] * pad + [4, "but"]
    return [head, data]


def test_player_and_outcome_after_column_40_are_read():
    _, parsed, errors, _ = merge_csv_files([("large.xlsx", _book(_wide(40)))])
    assert errors == []
    assert [(e["joueur"], e["issue"]) for e in parsed] == [("4", "but")]


def test_header_beyond_limit_refused_with_explanation():
    with pytest.raises(ValueError, match="au-delà de la colonne"):
        xlsx_to_csv(_book(_wide(MAX_COLS)))
    _, parsed, errors, _ = merge_csv_files([("trop_large.xlsx", _book(_wide(MAX_COLS)))])
    assert parsed == [] and any("au-delà de la colonne" in e for e in errors)


def test_stray_data_cell_beyond_limit_does_not_refuse():
    rows = _wide(0)
    rows[1] = rows[1] + [""] * MAX_COLS + ["note perdue"]
    _, parsed, errors, _ = merge_csv_files([("ok.xlsx", _book(rows))])
    assert errors == [] and len(parsed) == 1
