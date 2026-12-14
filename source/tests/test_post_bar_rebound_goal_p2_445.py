"""P2-445 : issue « Post/bar » (montant ou barre = poteau) et « Rebound goal » / « Goal (rebound) » / « But sur rebond »
(= but) refusées « issue de tir inconnue » ; mêmes écritures en type « type inconnu »."""
import csv
import io

import pytest

from analytics.app_bridge import merge_csv_files


def _row(kind, issue):
    text, _, errors, _ = merge_csv_files([('x.csv', f'periode;chrono;equipe;joueur;type;issue\n1;5:00;A;7;{kind};{issue}\n')])
    assert not errors, errors
    (row,) = csv.DictReader(io.StringIO(text))
    return row['type'], row['issue'], row['situation']


@pytest.mark.parametrize('kind,issue,expected', [
    ('tir', 'Post/bar', 'poteau'), ('Shot', 'Post / bar', 'poteau'), ('tir', 'Poteau/barre', 'poteau'),
    ('tir', 'Rebound goal', 'but'), ('tir', 'Goal (rebound)', 'but'), ('tir', 'But sur rebond', 'but'),
    ('Post/bar', '', 'poteau'), ('Rebound goal', '', 'but'), ('But sur rebond', '', 'but')])
def test_read(kind, issue, expected):
    assert _row(kind, issue) == ('tir', expected, '')


@pytest.mark.parametrize('issue', ['Stopped', 'High'])
def test_ambiguous_issues_still_rejected(issue):
    text, _, errors, _ = merge_csv_files([('x.csv', f'periode;chrono;equipe;joueur;type;issue\n1;5:00;A;7;tir;{issue}\n')])
    assert errors and len(text.strip().splitlines()) == 1
