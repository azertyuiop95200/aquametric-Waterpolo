"""P2-435 : timeline XML enregistrée en 8 bits (Windows-1252 / 1250) sans déclaration d'encodage ou avec une déclaration
« UTF-8 » fausse : fichier entier refusé avant (« XML illisible (not well-formed) ») dès le premier nom accentué."""
import pytest

from analytics.app_bridge import merge_csv_files, team_aliases


def _body(team, player_note):
    return ('<file><ALL_INSTANCES>'
            f'<instance><ID>1</ID><start>30</start><end>35</end><code>Tir</code>'
            f'<label><group>Période</group><text>1</text></label><label><group>Chrono</group><text>7:40</text></label>'
            f'<label><group>Équipe</group><text>{team}</text></label><label><group>Joueur</group><text>4</text></label>'
            f'<label><group>Résultat</group><text>But</text></label><label><text>{player_note}</text></label>'
            '</instance></ALL_INSTANCES></file>')


@pytest.mark.parametrize('decl, enc, team, note', [
    ('', 'cp1252', 'Sète', 'Léa Hébert à 5 m'),
    ('<?xml version="1.0" encoding="utf-8"?>\n', 'cp1252', 'Sète', 'Léa Hébert à 5 m'),
    ('', 'cp1250', 'Mladost', 'Igrač Đurić'),
    ('<?xml version="1.0" encoding="windows-1252"?>\n', 'cp1252', 'Sète', 'Léa Hébert à 5 m'),
])
def test_8bit_timeline_read(decl, enc, team, note):
    raw = (decl + _body(team, note)).encode(enc)
    _, parsed, errors, _ = merge_csv_files([('match.xml', raw)], aliases=team_aliases('Nice', team))
    assert not errors, errors
    assert len(parsed) == 1
    ev = parsed[0]
    assert (ev['periode'], ev['equipe'], ev['joueur'], ev['type'], ev['issue']) == (1, 'B', '4', 'tir', 'but')
    assert note in ev['note']


def test_broken_utf8_xml_still_refused_with_reason():
    raw = ('<file><ALL_INSTANCES><instance><start>1</start>' + '</file>').encode('utf-8')
    _, parsed, errors, _ = merge_csv_files([('cassé.xml', raw)])
    assert not parsed and any('XML illisible' in e for e in errors), errors


def test_8bit_broken_xml_still_refused():
    raw = '<file><ALL_INSTANCES><instance><start>1</start><code>Tir à 5 m</code></file>'.encode('cp1252')
    _, parsed, errors, _ = merge_csv_files([('cassé.xml', raw)])
    assert not parsed and any('XML illisible' in e for e in errors), errors
