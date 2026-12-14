"""P2-443 : « Kickout drawn », « Drew exclusion / penalty / foul » (faute OBTENUE : faute de l'autre équipe, joueuse de
la ligne en provocatrice) et boutons « Wide », « Hit the post / bar » (tir hors cadre / poteau) étaient rejetés
« type inconnu »."""
import csv
import io

import pytest

from analytics.app_bridge import merge_csv_files


def _rows(event):
    text, _, errors, _ = merge_csv_files([('x.csv', f'Quarter,Clock,Team,Player,Event\n1,5:00,A,7,{event}\n')])
    assert not errors, errors
    return list(csv.DictReader(io.StringIO(text)))


@pytest.mark.parametrize('event,kind', [('Kickout drawn', 'exclusion'), ('Drew exclusion', 'exclusion'),
                                        ('Drew ejection', 'exclusion'), ('Drew penalty', 'penalty_concede'),
                                        ('Drew foul', 'faute')])
def test_drawn_foul_is_committed_by_the_other_team(event, kind):
    (row,) = _rows(event)
    assert (row['type'], row['equipe'], row['joueur'], row['joueur2']) == (kind, 'B', '', '7')


@pytest.mark.parametrize('event,issue', [('Wide', 'hors_cadre'), ('Hit the post', 'poteau'), ('Hit the bar', 'poteau')])
def test_shot_outcome_buttons(event, issue):
    (row,) = _rows(event)
    assert (row['type'], row['issue'], row['equipe'], row['joueur']) == ('tir', issue, 'A', '7')
