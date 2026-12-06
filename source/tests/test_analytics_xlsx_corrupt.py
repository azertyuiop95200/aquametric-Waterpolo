"""P1-164 : un classeur .xlsx endommagé est refusé avec un message, jamais une erreur serveur."""
import io
import zipfile

import pytest

from analytics.app_bridge import merge_csv_files
from analytics.xlsx_import import xlsx_sheets
from tests.test_analytics_xlsx_sheets import HEAD, _workbook


def _rezip(raw, mutate=None, compression=zipfile.ZIP_STORED):
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as zi, zipfile.ZipFile(buf, 'w', compression) as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            zo.writestr(info.filename, mutate(info.filename, data) if mutate else data)
    return buf.getvalue()


def _valid():
    return _workbook([('Q1', [HEAD, [1, '7:00', 'A', 5, 'tir', 'but']])])


def test_bad_checksum_is_a_readable_refusal():
    data = bytearray(_rezip(_valid()))
    k = data.find(b'<sheetData>')
    data[k + 3] = ord('X')  # contenu modifié, somme de contrôle inchangée
    with pytest.raises(ValueError, match='illisible'):
        xlsx_sheets(bytes(data))
    _, parsed, errors, _ = merge_csv_files([('m.xlsx', bytes(data))])
    assert not parsed and errors and 'illisible' in errors[0]


def test_broken_styles_xml_is_a_readable_refusal():
    raw = _valid()
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as zi, zipfile.ZipFile(buf, 'w') as zo:
        for info in zi.infolist():
            zo.writestr(info.filename, zi.read(info.filename))
        zo.writestr('xl/styles.xml', '<styleSheet><cellXfs>')
    _, parsed, errors, _ = merge_csv_files([('m.xlsx', buf.getvalue())])
    assert not parsed and errors and 'illisible' in errors[0]


def test_valid_workbook_still_reads():
    _, parsed, errors, _ = merge_csv_files([('m.xlsx', _rezip(_valid()))])
    assert not errors and len(parsed) == 1
