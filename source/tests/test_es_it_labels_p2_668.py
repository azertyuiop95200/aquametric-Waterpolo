"""P2-668 : libellés espagnols / italiens refusés « type inconnu » alors que leur équivalent anglais était lu :
« Bloqueo » / « Stoppata » (= Block), « Sprint vinto / ganado » (= Sprint won), « Larguero » / « Traversa » / « Palo » /
« Tiro alla traversa » (= Crossbar), « Tiro bloccato » (= tir contré), « Asistencia » (= Assist), « controfuga »."""
import pytest

from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _read(body):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + body).encode())], conflicts=[])
    return rows, errors


@pytest.mark.parametrize('label,english', [
    ('Bloqueo', 'Block'), ('Stoppata', 'Block'), ('Sprint vinto', 'Sprint won'), ('Sprint ganado', 'Sprint won'),
    ('Larguero', 'Crossbar'), ('Traversa', 'Crossbar'), ('Palo', 'Crossbar'), ('Tiro al larguero', 'Crossbar'),
    ('Tiro alla traversa', 'Crossbar'), ('Tiro bloccato', 'Tir contré'),
])
def test_same_reading_as_english(label, english):
    rows, errors = _read(f"1,7:00,A,5,{label},,\n")
    ref, _ = _read(f"1,7:00,A,5,{english},,\n")
    assert errors == [] and ref
    keys = ('equipe', 'joueur', 'joueur2', 'type', 'issue', 'situation')
    assert [tuple(r[k] for k in keys) for r in rows] == [tuple(r[k] for k in keys) for r in ref]


def test_asistencia_is_assist_of_goal():
    rows, errors = _read("1,7:00,A,5,Gol,,\n1,7:00,A,8,Asistencia,,\n")
    assert errors == []
    assert [(r['type'], r['issue'], r['joueur'], r['joueur2']) for r in rows] == [('tir', 'but', '5', '8')]


def test_controfuga_situation():
    rows, errors = _read("1,7:00,A,5,Tiro in controfuga,Parata,\n")
    assert errors == [] and [(r['type'], r['issue'], r['situation']) for r in rows] == [('tir', 'arret', 'contre_attaque')]
