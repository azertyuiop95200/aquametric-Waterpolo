"""Import Excel : toutes les feuilles du classeur sont lues, pas seulement la première (P1-48)."""
import io
import zipfile
from xml.sax.saxutils import escape

import pytest

from analytics import box_score
from analytics.app_bridge import merge_csv_files, workbook_parts
from analytics.xlsx_import import xlsx_sheets, xlsx_to_csv

HEAD = ["periode", "chrono", "equipe", "joueur", "type", "issue"]


def _cell(ref, value):
    if isinstance(value, (int, float)):
        return f'<c r="{ref}"><v>{value}</v></c>'
    text = escape(str(value))
    return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'


def _workbook(sheets):
    """Classeur .xlsx minimal écrit à la main (sans openpyxl, absent de la CI) : une feuille par entrée."""
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rns = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        entries = "".join(f'<sheet name="{escape(n)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, (n, _) in enumerate(sheets))
        z.writestr("xl/workbook.xml", f'<?xml version="1.0"?><workbook {ns} {rns}><sheets>{entries}</sheets></workbook>')
        rels = "".join(f'<Relationship Id="rId{i + 1}" Type="worksheet" Target="worksheets/sheet{i + 1}.xml"/>'
                       for i in range(len(sheets)))
        z.writestr("xl/_rels/workbook.xml.rels",
                   f'<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rels}</Relationships>')
        for i, (_, rows) in enumerate(sheets):
            body = "".join(f'<row r="{r + 1}">' + "".join(_cell(f"{chr(65 + c)}{r + 1}", v) for c, v in enumerate(row)) + "</row>"
                           for r, row in enumerate(rows))
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", f'<?xml version="1.0"?><worksheet {ns}><sheetData>{body}</sheetData></worksheet>')
    return buf.getvalue()


def test_one_sheet_per_period_is_fully_imported():
    raw = _workbook([("Infos", [["Match", "Granville - Nice"], ["Date", "2026-11-28"]]),
                     ("Q1", [HEAD, [1, "7:00", "A", 4, "tir", "but"]]),
                     ("Q2", [HEAD, [2, "6:00", "B", 7, "tir", "but"], [2, "3:00", "A", 4, "tir", "arret"]]),
                     ("Vide", [])])
    assert [n for n, _ in xlsx_sheets(raw)] == ["Infos", "Q1", "Q2"]
    _, parsed, errors, _ = merge_csv_files([("match.xlsx", raw)])
    assert [(e['periode'], e['equipe'], e['issue']) for e in parsed] == [(1, 'A', 'but'), (2, 'B', 'but'), (2, 'A', 'arret')]
    # La feuille annexe est dite, jamais lue comme des événements.
    assert errors == [e for e in errors if "match.xlsx › Infos : feuille ignorée" in e] and len(errors) == 1
    # Ancien comportement de xlsx_to_csv inchangé : première feuille seule.
    assert xlsx_to_csv(raw).startswith("match,")


def test_single_sheet_label_is_unchanged():
    raw = _workbook([("Feuil1", [HEAD, [1, "7:00", "A", 4, "tir", "pas_une_issue"]])])
    _, parsed, errors, _ = merge_csv_files([("seul.xlsx", raw)])
    assert not parsed and errors and errors[0].startswith("seul.xlsx, ligne 2")


def test_box_score_sheet_is_left_out_of_events():
    raw = _workbook([("Evenements", [HEAD, [1, "7:00", "A", 5, "tir", "but"]]),
                     ("Totaux", [["Team", "Cap", "Name", "Goals", "Shots"], ["A", 5, "Martin", 2, 4]])])
    parts = workbook_parts("m.xlsx", raw)
    assert [label for label, _ in parts] == ["m.xlsx › Evenements"]
    _, parsed, errors, _ = merge_csv_files([("m.xlsx", raw)])
    assert len(parsed) == 1 and not errors
    boxes = [(n, t) for n, t in xlsx_sheets(raw) if box_score.is_box_score(t)]
    rows, box_errors = box_score.parse_files(boxes)
    assert not box_errors and rows[0]['buts'] == 2


def test_workbook_with_only_box_scores_is_not_an_event_log():
    raw = _workbook([("A", [["Team", "Cap", "Goals"], ["A", 5, 2]]), ("B", [["Team", "Cap", "Goals"], ["B", 4, 1]])])
    with pytest.raises(ValueError):
        workbook_parts("t.xlsx", raw)


def test_period_taken_from_sheet_or_file_name_when_column_absent():
    # P2-51 : une feuille / un fichier par période sans colonne « periode » : le nom (Q1, 2nd, Période 3) la donne.
    head = ["chrono", "equipe", "joueur", "type", "issue"]
    raw = _workbook([("Q1", [head, ["7:00", "A", 4, "tir", "but"]]),
                     ("2nd", [head, ["6:00", "B", 7, "tir", "but"]]),
                     ("Feuil3", [head, ["5:00", "A", 4, "tir", "but"]])])
    _, parsed, errors, _ = merge_csv_files([("m.xlsx", raw), ("Période 3.csv", "chrono;equipe;type;issue\n4:00;B;tir;arret\n")])
    assert [(e['periode'], e['equipe']) for e in parsed] == [(1, 'A'), (2, 'B'), (3, 'B')]
    # « Feuil3 » ne dit pas la période : refusée, rien de deviné.
    assert len(errors) == 1 and "Feuil3" in errors[0] and "periode" in errors[0]
    # Une colonne période présente prime toujours sur le nom.
    _, parsed, _, _ = merge_csv_files([("Q1.csv", "periode,chrono,equipe,type,issue\n2,7:00,A,tir,but\n")])
    assert parsed[0]['periode'] == 2


def test_period_from_name_rules():
    from analytics.app_bridge import period_from_name
    assert period_from_name("Q2.csv") == "2"
    assert period_from_name("x.xlsx › 4e") == "4"
    assert period_from_name("OT.csv") == "5"
    assert period_from_name("2.csv") is None
    assert period_from_name("match_q2.csv") is None
    assert period_from_name("Feuil1") is None


def test_team_taken_from_file_or_sheet_name_when_column_absent():
    # P2-53 : un fichier / une feuille par équipe, nommé exactement comme l'équipe ; sinon refus, rien de deviné.
    from analytics.app_bridge import team_aliases, team_from_name
    aliases = team_aliases("Granville", "CN Nice")
    head = ["periode", "chrono", "joueur", "type", "issue"]
    raw = _workbook([("Granville", [head, [1, "7:00", 4, "tir", "but"]]), ("cn nice", [head, [1, "6:00", 7, "tir", "but"]])])
    _, parsed, errors, _ = merge_csv_files([("m.xlsx", raw), ("Nice.csv", "periode,chrono,type,issue\n2,5:00,tir,but\n")],
                                           aliases=aliases)
    assert [(e['periode'], e['equipe']) for e in parsed] == [(1, 'A'), (1, 'B')]
    assert len(errors) == 1 and errors[0].startswith("Nice.csv") and "equipe" in errors[0]
    assert team_from_name("b.csv") == "B" and team_from_name("Granville.csv") is None
