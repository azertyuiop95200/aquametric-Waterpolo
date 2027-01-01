"""P2-2461 : classeur à onglets « Domicile » / « Visiteurs » (ou fichiers « Home.csv » / « Away.csv », « Blancs » / « Bleus »)
sans colonne équipe, importé sans le réglage « Notre équipe » : refus « choisir l'équipe de ces fichiers, ou le nommer comme
l'équipe » — rien ne disait que ce nom suffit dès que l'on dit où jouait son équipe, et la question « Notre équipe » n'était
pas posée. Avec le réglage, l'import lit déjà l'équipe dans le nom (inchangé, jamais deviné sans lui)."""
import io

import openpyxl

from analytics.app_bridge import import_questions, merge_csv_files, team_aliases

NAMES = team_aliases('Granville', 'Lille')
SHEET = [('Période', 'Chrono', 'N°', 'Action', 'Résultat'), (1, '7:40', 4, 'Tir', 'But'), (2, '5:30', 9, 'Tir', 'Arrêt')]


def _book(*titles):
    wb = openpyxl.Workbook()
    wb.active.title = titles[0]
    for t in titles[1:]:
        wb.create_sheet(t)
    for ws in wb.worksheets:
        for r in SHEET:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_venue_sheets_refusal_points_to_our_team_setting():
    raw = _book('Domicile', 'Visiteurs')
    _, parsed, errors, _ = merge_csv_files([('m.xlsx', raw)], aliases=NAMES)
    assert not parsed and len(errors) == 2
    assert "feuille nommée « Domicile » : indiquer si votre équipe jouait à domicile ou à l'extérieur" in errors[0]
    assert "feuille nommée « Visiteurs »" in errors[1]
    assert import_questions([('m.xlsx', raw)], NAMES, check_team=True)['domicile'] == ['m.xlsx']


def test_venue_files_and_cap_colours():
    text = 'periode;chrono;bonnet;action;resultat\n1;7:30;7;tir;but\n'.encode()
    _, _, errors, _ = merge_csv_files([('Home.csv', text), ('Away.csv', text)], aliases=NAMES)
    assert any("fichier nommé « Home » : indiquer si votre équipe jouait" in e for e in errors)
    _, _, errors, _ = merge_csv_files([('m.xlsx', _book('Blancs', 'Bleus'))], aliases=NAMES)
    assert all("indiquer la couleur de bonnet de votre équipe" in e for e in errors) and len(errors) == 2


def test_with_setting_sheets_are_read_and_other_names_unchanged():
    raw = _book('Domicile', 'Visiteurs')
    _, parsed, errors, _ = merge_csv_files([('m.xlsx', raw)], aliases={**NAMES, **team_aliases('Granville', 'Lille', 'domicile')})
    assert parsed and not errors
    _, _, errors, _ = merge_csv_files([('m.xlsx', _book('Feuil1', 'Feuil2'))], aliases=NAMES)
    assert errors and not any('Notre équipe' in e for e in errors)
