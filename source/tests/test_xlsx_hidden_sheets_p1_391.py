"""P1-391 : les feuilles MASQUÉES d'un classeur (listes déroulantes, feuille « Exemple » d'un modèle d'entraîneur) ne sont
plus lues comme des actions du match — leurs lignes d'exemple comptaient comme des buts — et leur mise à l'écart est dite."""
import io
import os
import uuid
import zipfile

import pytest

from analytics.app_bridge import merge_csv_files
from analytics.xlsx_import import ods_sheets, xlsx_sheets

from tests.test_analytics_xlsx_sheets import HEAD, _workbook
from tests.test_ods_xlsm_import_p2_335 import _ods

SAISIE = ("Saisie", [HEAD, [1, "7:00", "A", 4, "tir", "but"], [2, "6:00", "B", 7, "tir", "arret"]])
LISTES = ("Listes", [["type", "issue", "equipe"], ["tir", "but", "A"], ["tir", "arret", "B"]])
EXEMPLE = ("Exemple", [HEAD, [1, "5:00", "A", 9, "tir", "but"], [1, "4:00", "B", 3, "tir", "but"]])


def _hide(raw, states):
    """Marque des feuilles masquées dans workbook.xml : {sheetId: "hidden" | "veryHidden"}."""
    src, out = zipfile.ZipFile(io.BytesIO(raw)), io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name in src.namelist():
            data = src.read(name)
            if name == "xl/workbook.xml":
                for sheet_id, state in states.items():
                    data = data.replace(f'sheetId="{sheet_id}"'.encode(), f'sheetId="{sheet_id}" state="{state}"'.encode())
            z.writestr(name, data)
    return out.getvalue()


def _hide_ods(raw, names):
    src, out = zipfile.ZipFile(io.BytesIO(raw)), io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == "content.xml":
                text = data.decode()
                text = text.replace(
                    "<office:body>",
                    '<office:automatic-styles xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0">'
                    '<style:style style:name="ta2" style:family="table">'
                    '<style:table-properties table:display="false"/></style:style></office:automatic-styles><office:body>')
                for n in names:
                    text = text.replace(f'table:name="{n}"', f'table:name="{n}" table:style-name="ta2"')
                data = text.encode()
            z.writestr(info, data)
    return out.getvalue()


def test_hidden_example_sheet_is_not_counted_and_is_reported():
    raw = _hide(_workbook([SAISIE, LISTES, EXEMPLE]), {2: "hidden", 3: "veryHidden"})
    hidden = []
    assert [n for n, _ in xlsx_sheets(raw, hidden=hidden)] == ["Saisie"] and hidden == ["Listes", "Exemple"]
    _, parsed, errors, _ = merge_csv_files([("modele.xlsx", raw)])
    # Avant : 4 actions, dont les 2 buts d'exemple (score 2 – 1 au lieu de 1 – 0).
    assert [(e["periode"], e["equipe"], e["joueur"], e["issue"]) for e in parsed] == [(1, "A", "4", "but"), (2, "B", "7", "arret")]
    assert any("modele.xlsx › Exemple : feuille masquée non lue" in e for e in errors)
    assert any("modele.xlsx › Listes : feuille masquée non lue" in e for e in errors)


def test_visible_sheets_unchanged():
    raw = _workbook([SAISIE, EXEMPLE])
    _, parsed, errors, _ = merge_csv_files([("visible.xlsx", raw)])
    assert len(parsed) == 4 and not any("masquée" in e for e in errors)


def test_only_hidden_sheets_with_data_is_an_explicit_refusal():
    raw = _hide(_workbook([("Vide", []), EXEMPLE]), {2: "hidden"})
    with pytest.raises(ValueError, match="seules des feuilles masquées.*Exemple"):
        xlsx_sheets(raw)
    _, parsed, errors, _ = merge_csv_files([("cache.xlsx", raw)])
    assert not parsed and any("Afficher" in e for e in errors)


def test_hidden_ods_sheet_is_not_counted():
    raw = _hide_ods(_ods([SAISIE, EXEMPLE], trailing_empty_rows=3), ["Exemple"])
    hidden = []
    assert [n for n, _ in ods_sheets(raw, hidden=hidden)] == ["Saisie"] and hidden == ["Exemple"]
    _, parsed, errors, _ = merge_csv_files([("modele.ods", raw)])
    assert len(parsed) == 2 and any("Exemple : feuille masquée non lue" in e for e in errors)


def test_new_analysis_from_template_with_hidden_example_gives_true_score():
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from main import app

    client = TestClient(app)
    r = client.post("/register", data={"name": "Modele", "email": f"modele-{uuid.uuid4().hex[:10]}@example.com",
                                       "password": "password123"}, follow_redirects=False)
    assert r.status_code == 303
    raw = _hide(_workbook([SAISIE, EXEMPLE]), {2: "hidden"})
    r = client.post("/stats/import/new", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv"},
                    files={"files": ("modele.xlsx", raw,
                                     "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    report = client.get(r.headers["location"]).text
    assert "1 – 0" in report and "2 – 1" not in report
