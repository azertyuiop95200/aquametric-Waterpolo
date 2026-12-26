"""P3-1271 : en-tête « Crono » / « Cronómetro » (timelines et feuilles espagnoles, italiennes) = chrono du tableau, comme « Chrono »."""
from analytics.app_bridge import _header_map, merge_csv_files, team_aliases
from tests.test_analytics_timeline_xml import _instance, _xml


def test_crono_headers_are_the_scoreboard_clock():
    assert _header_map(['Crono']) == {'Crono': 'chrono'}
    assert _header_map(['Cronómetro']) == {'Cronómetro': 'chrono'}
    assert _header_map(['Tiempo'])['Tiempo'] != 'chrono'  # ambigu : jamais lu comme chrono


def test_spanish_timeline_with_crono_is_imported():
    raw = _xml(_instance(100, 'Tiro', [('Periodo', '1'), ('Crono', '7:30'), ('Equipo', 'LILLE UC'), ('Jugadora', '7'),
                                       ('Resultado', 'Gol')]))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)], aliases=team_aliases('Lille', 'Granville'))
    assert not errors, errors
    assert [(e['periode'], e['chrono'], e['equipe'], e['joueur'], e['type'], e['issue']) for e in parsed] == [
        (1, 450.0, 'A', '7', 'tir', 'but')]
