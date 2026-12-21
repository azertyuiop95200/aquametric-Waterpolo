"""P2-748 : liste d'étiquettes JSON à un seul élément rangée comme les listes plus longues (sinon colonne simple)."""
import json

from analytics.app_bridge import merge_csv_files


def _read(**action):
    raw = json.dumps([{'period': 1, 'clock': '5:00', 'team': 'A', 'player': 7, **action}]).encode()
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)], conflicts=conflicts)
    return [(e['type'], e['issue']) for e in parsed], errors, conflicts


def test_single_type_tag_with_a_result_is_read():
    rows, errors, _ = _read(tags=['Shot'], result='goal')
    assert not errors and rows == [('tir', 'but')]


def test_single_issue_tag_completes_the_type():
    rows, errors, _ = _read(type='shot', tags=['Saved'])
    assert not errors and rows == [('tir', 'arret')]


def test_unknown_single_tag_stays_an_unread_column_never_rejects():
    rows, errors, conflicts = _read(type='shot', result='goal', tags=['Lob'])
    assert not errors and rows == [('tir', 'but')]
    assert any('« tags »' in c for c in conflicts)


def test_single_tag_that_cannot_be_placed_never_overrides_the_written_issue():
    # P2-755 : la contradiction (arrêt écrit, étiquette « but ») est maintenant refusée, jamais tranchée ; l'issue écrite
    # n'est toujours jamais remplacée par l'étiquette.
    rows, errors, conflicts = _read(type='shot', result='saved', tags=['Goal'])
    assert ('tir', 'but') not in rows and rows == [] and 'contredit' in errors[0]
