"""P2-676 : « Tir 6c5 - Raté » / « Tir (revers) - Raté » + issue « But » (contradiction) ou « Raté » (ambiguë) étaient
refusés « type inconnu » ; désormais refusés AVEC la raison, comme « Tir - Raté » + « But » (P2-396). Jamais tranché.
« Tir (revers) - Raté » + issue non-but = tir de revers avec cette issue (comme P2-667)."""
import pytest

from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _read(label, issue=''):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + f"1,7:00,A,5,{label},{issue},\n").encode())],
                                         conflicts=[])
    return [(r['type'], r['issue'], r['situation'], r.get('note', '')) for r in rows], errors


@pytest.mark.parametrize('label,issue', [
    ('Tir 6c5 - Raté', 'But'), ('Tir 6c5 - Raté', 'Raté'), ('Tir (6c5) raté', 'Goal'),
    ('Shot - Missed or saved', 'Goal'), ('Tir (revers) - Raté', 'But'), ('Tir (revers) - Raté', 'Raté'),
])
def test_contradiction_or_ambiguous_issue_refused_with_reason(label, issue):
    rows, errors = _read(label, issue)
    assert rows == [] and len(errors) == 1
    assert 'type inconnu' not in errors[0] and 'tir raté' in errors[0] and "préciser l'issue" in errors[0]


def test_backhand_failed_shot_with_clear_issue_is_read():
    rows, errors = _read('Tir (revers) - Raté', 'Arrêté')
    assert errors == [] and rows == [('tir', 'arret', 'jeu_place', 'revers')]


def test_unchanged_reads():
    assert _read('Tir 6c5 - Raté', 'Arrêté')[0] == [('tir', 'arret', 'superiorite', '')]
    assert _read('Tir - Raté', 'But')[0] == []
    rows, errors = _read('Shot - Off', 'Blocked')  # « off » n'est pas un « raté » : décision P2-667 inchangée
    assert rows == [] and len(errors) == 1
