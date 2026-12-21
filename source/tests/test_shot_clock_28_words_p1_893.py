"""P1-893 : durées de juillet 2025 (possession 28 s, exclusion 18 s) écrites dans les fichiers importés : lues exactement
comme les anciennes (30 s, 20 s) ; avant, « type inconnu » ou raison de la perte ignorée."""
import re

import pytest

from analytics.app_bridge import TYPE_SYNONYMS, UNCOUNTED_TYPES, merge_csv_files

HEAD = 'periode,chrono,equipe,bonnet,type,issue,situation\n'
NEW = {'30': '28', '20': '18'}
OLD_DURATION = re.compile(r'(?<!\d)(20|30)(?!\d)')


def _read(cells):
    csv, _rows, errors, _dup = merge_csv_files([('x.csv', (HEAD + f'1,7:00,A,5,{cells}\n').encode())])[:4]
    body = csv.splitlines()[1:]
    return (body[0].split(',')[4:6] if body else None), errors


@pytest.mark.parametrize('cells, want', [
    ('28 s,,', ['perte', 'fin_30s']), ('28 secondes,,', ['perte', 'fin_30s']), ('28 second violation,,', ['perte', 'fin_30s']),
    ('Turnover - 28s,,', ['perte', 'fin_30s']), ('Perte (28 s),,', ['perte', 'fin_30s']),
    ('Perte,dépassement des 28 s,', ['perte', 'fin_30s']), ('Possession,28 s,', ['possession', 'fin_30s']),
    ('Exclusion 18 s,,', ['exclusion', '']), ('Exclusion (18 sec),,', ['exclusion', '']), ('Exclusion,18s,', ['exclusion', ''])])
def test_new_durations_are_read(cells, want):
    row, errors = _read(cells)
    assert row == want, errors


def test_every_known_word_reads_the_same_with_both_durations():
    words = [w for d in (TYPE_SYNONYMS, UNCOUNTED_TYPES) for w in d if OLD_DURATION.search(w)]
    assert len(words) > 30
    for word in words:
        new = OLD_DURATION.sub(lambda m: NEW[m[1]], word)
        a, b = _read(word.replace('_', ' ') + ',,'), _read(new.replace('_', ' ') + ',,')
        assert a[0] == b[0] and len(a[1]) == len(b[1]), (word, a, b)


def test_shot_clock_reset_is_still_not_an_action():
    row, errors = _read('Reset 18,,')
    assert row is None and 'pas de statistique de jeu' in errors[0]


def test_other_numbers_are_not_durations():
    for word in ('29 s', '128 s', 'Exclusion 19 s'):
        assert _read(word + ',,')[0] is None, word


@pytest.mark.parametrize('note', ['28 s dépassées', '30 s dépassées'])
def test_loss_reason_in_video_events_notes(note):
    from types import SimpleNamespace

    from services import performance_intelligence, player_deep_metrics, ultimate_analytics
    event = SimpleNamespace(event_type='turnover', note=note)
    for module in (performance_intelligence, player_deep_metrics, ultimate_analytics):
        assert module._loss_reason(event) == 'shot_clock', module.__name__
