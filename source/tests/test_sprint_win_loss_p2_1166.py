"""P2-1166 : sprint d'issue « Win » / « Loss » : avant, rejeté alors que « Won » / « Lost » étaient lus (même sens)."""
from analytics.app_bridge import merge_csv_files


def _first(result):
    csv = f'Period,Clock,Team,Event,Result,Player\n1,7:00,A,Sprint,{result},5\n1,6:00,B,Shot,Goal,3\n'.encode()
    _, rows, errors, _ = merge_csv_files([('m.csv', csv)])
    assert not errors
    return rows[0]['type'], rows[0]['issue'], rows[0]['equipe']


def test_win_like_won():
    assert _first('Win') == _first('Won') == ('sprint', 'gagne', 'A')


def test_loss_like_lost():
    # sprint perdu par A = gagné par B (retourné, comme « Lost »)
    assert _first('Loss') == _first('Lost') == ('sprint', '', 'B')
