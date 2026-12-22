"""P2-1132 : « Scored by », « Goalscorer », « Scorer name », « Saved by », « Assister » lues (avant : colonnes non lues,
buts sans buteuse, arrêts sans gardienne). « Taken by », « Pass from », « Goal by » restent non lues (sens ambigu)."""
import pytest

from analytics.app_bridge import _header_map, merge_csv_files


@pytest.mark.parametrize('header, key', [('Scored by', 'joueur'), ('Goalscorer', 'joueur'), ('Scorer name', 'joueur'),
                                         ('Saved by', 'gardienne'), ('Assister', 'joueur2')])
def test_headers_read(header, key):
    assert _header_map([header]).get(header) == key


# « Pass from » : lu depuis P1-1160 comme « Passeur » (test_action_object_players_p1_1160.py).
@pytest.mark.parametrize('header', ['Taken by', 'Goal by'])
def test_ambiguous_headers_stay_unread(header):
    assert _header_map([header]).get(header) not in ('joueur', 'joueur2', 'gardienne', 'equipe')


def test_goal_and_save_rows():
    csv = (b'Period,Clock,Team,Event,Result,Scored by,Assister,Saved by\n'
           b'1,7:00,A,Shot,Goal,5,4,\n1,6:00,B,Shot,Saved,9,,1\n')
    _, rows, errors, _ = merge_csv_files([('m.csv', csv)])
    assert not errors
    assert (rows[0]['joueur'], rows[0]['joueur2']) == ('5', '4')
    assert (rows[1]['joueur'], rows[1]['gardienne'], rows[1]['issue']) == ('9', '1', 'arret')
