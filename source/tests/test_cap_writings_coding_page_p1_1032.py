"""P1-1032 : bonnets « #7 » / « 07 » / « 7 » mélangés dans le codage (page de codage, API) = une seule joueuse."""
from analytics.app_bridge import validate_payload
from analytics.events import _cap_text, compute


def test_cap_text():
    assert [_cap_text(x) for x in ['#7', '07', ' 7 ', '# 12', 'Dupont', '1A', '', '0']] == ['7', '7', '7', '12', 'Dupont', '1A', '', '0']


def test_mixed_writings_one_player_in_network_and_assists():
    ev = [dict(periode=1, chrono='7:50', equipe='A', joueur='5', joueur2='7', type='passe', issue='reussie'),
          dict(periode=1, chrono='7:45', equipe='A', joueur='#7', joueur2='05', type='passe', issue='reussie'),
          dict(periode=1, chrono='7:40', equipe='A', joueur='05', joueur2='#7', type='passe', issue='reussie'),
          dict(periode=1, chrono='7:35', equipe='A', joueur='7', type='tir', issue='but'),
          dict(periode=1, chrono='7:30', equipe='B', joueur='3', type='tir', issue='arret', gardienne='#01')]
    _text, parsed, errors, _names = validate_payload({'events': ev, 'equipes': ['A', 'B']})
    assert not errors
    S = compute(parsed)
    P = S['equipes']['A']['passes']
    assert dict(P['reseau']) == {('5', '7'): 2, ('7', '5'): 1}
    assert set(P['joueuses']) == {'5', '7'}
    J = S['joueuses']
    assert J[('A', '7')]['buts'] == 1 and J[('A', '5')]['passes_dec'] == 1  # passe décisive déduite (P1-162)
    assert not any(k[1].startswith(('#', '0')) for k in J)
