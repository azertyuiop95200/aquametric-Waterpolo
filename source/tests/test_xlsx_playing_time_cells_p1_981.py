"""P1-981 : classeur Excel dont la colonne « Temps de jeu » (ou « Temps de jeu Q1 »…) est au format heure : la case « 24:35 » était lue 0,017 minute
(fraction de jour), sans un mot — seul l'en-tête « Min » était converti. Lue 24:35 ; une colonne de temps du journal n'est jamais prise pour un temps de jeu."""
import datetime
import io

import pytest

from analytics import box_score, quarter_columns
from analytics.xlsx_import import xlsx_sheets

openpyxl = pytest.importorskip('openpyxl')


def _book(head, *rows):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(head)
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return xlsx_sheets(out.getvalue())[0][1]


@pytest.mark.parametrize('header', ['Temps de jeu', 'Temps joué', 'Minutes jouées', 'Playing time', 'Min'])
def test_time_formatted_playing_time(header):
    text = _book(['Équipe', 'Bonnet', 'Nom', 'Buts', header], ['A', 5, 'Ana', 2, datetime.time(0, 24, 35)],
                 ['A', 6, 'Léa', 1, datetime.timedelta(minutes=12, seconds=5)])
    rows, errors = box_score.parse_files([('f.xlsx', text)])
    assert not errors and {r['joueur']: r['minutes'] for r in rows} == {'5': 24.58, '6': 12.08}


def test_time_formatted_quarters_added():
    head = ['Équipe', 'Bonnet', 'Nom', 'Buts', 'Temps de jeu Q1', 'Temps de jeu Q2', 'Q3 Temps de jeu', 'Temps de jeu Q4']
    text = _book(head, ['A', 5, 'Ana', 2, *(datetime.time(0, m, s) for m, s in ((8, 0), (7, 30), (6, 0), (7, 15)))])
    rows, errors = box_score.parse_files([('f.xlsx', quarter_columns.tidy(text))])  # « Q3 Temps de jeu » remis en ordre comme à l'import
    assert not errors and rows[0]['minutes'] == 28.75


def test_journal_time_column_unchanged():
    text = _book(['Quart', 'Chrono', 'Équipe', 'Bonnet', 'Action'], [1, datetime.time(0, 7, 15), 'A', 5, 'But'])
    assert '07:15' in text and 'minutes' not in text.split('\n')[0]
