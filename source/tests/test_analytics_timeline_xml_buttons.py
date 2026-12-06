"""Timelines XML : boutons « <équipe> <action> » (P2-135), boutons = bonnets (P2-136), consigne d'erreur juste (P2-134)."""
from analytics.app_bridge import merge_csv_files, team_aliases
from tests.test_analytics_timeline_xml import _instance, _xml


def test_team_action_button_is_split_with_the_match_team_names():
    raw = _xml(_instance(100, 'Lyon Shot', [('Period', '1'), ('Clock', '5:32'), ('Player', '7'), ('Result', 'Goal')]),
               _instance(130, 'Exclusion - Nice', [('Period', '1'), ('Clock', '5:01'), ('Player', '4')]))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)], aliases=team_aliases('Lyon', 'Nice'))
    assert not errors, errors
    got = sorted((e['equipe'], e['joueur'], e['type'], e['issue']) for e in parsed)
    assert got == [('A', '7', 'tir', 'but'), ('B', '4', 'exclusion', '')]


def test_button_with_an_unknown_team_is_rejected_not_guessed():
    raw = _xml(_instance(100, 'Lyon Shot', [('Period', '1'), ('Clock', '5:32'), ('Result', 'Goal')]),
               _instance(130, 'Paris Shot', [('Period', '1'), ('Clock', '5:01'), ('Result', 'Goal')]))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)], aliases=team_aliases('Lyon', 'Nice'))
    assert [e['equipe'] for e in parsed] == ['A']
    assert len(errors) == 1 and 'ligne 3' in errors[0], errors


def test_without_team_names_the_button_is_not_split_and_the_hint_names_the_team_group():
    raw = _xml(_instance(100, 'Lyon Shot', [('Period', '1'), ('Clock', '5:32'), ('Result', 'Goal')]))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)])
    assert not parsed
    assert len(errors) == 1 and 'absentes : equipe' in errors[0], errors
    assert '« Team »' in errors[0] and 'Period' not in errors[0], errors


def test_cap_number_button_fills_the_player_column():
    raw = _xml(_instance(100, '#7', [('Period', '1'), ('Clock', '5:32'), ('Team', 'A'), ('Action', 'Shot'),
                                     ('Outcome', 'Goal')]),
               _instance(120, '4 Dupont', [('Period', '1'), ('Clock', '5:10'), ('Team', 'B'), ('Action', 'Turnover')]))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)])
    assert not errors, errors
    got = {e['joueur']: e for e in parsed}
    assert got['7']['type'] == 'tir' and got['4']['type'] == 'perte'
    assert 'Dupont' in got['4']['note']


def test_button_that_is_not_a_cap_stays_a_note():
    raw = _xml(_instance(100, '#7', [('Period', '1'), ('Clock', '5:32'), ('Team', 'A'), ('Action', 'Shot'),
                                     ('Outcome', 'Goal')]),
               _instance(120, 'Attaque 2', [('Period', '1'), ('Clock', '5:10'), ('Team', 'B'), ('Action', 'Turnover')]))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)])
    assert not errors, errors
    assert all(e['joueur'] == '' for e in parsed)
    assert any('#7' in e['note'] for e in parsed)


def test_clip_start_is_announced_as_possibly_early_p1_184():
    clip = _xml(_instance(100, 'Shot', [('Period', '1'), ('Clock', '5:32'), ('Team', 'A'), ('Result', 'Goal')], end=110),
                _instance(200, 'Shot', [('Period', '1'), ('Clock', '4:00'), ('Team', 'B'), ('Result', 'Goal')], end=208))
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.xml', clip)], conflicts=conflicts)
    assert not errors and len(parsed) == 2
    assert [e['video_s'] for e in sorted(parsed, key=lambda e: e['video_s'])] == [100.0, 200.0]  # jamais décalé
    assert any('DÉBUT de chaque clip' in c and 'médiane 10 s' in c for c in conflicts), conflicts
    instant = _xml(_instance(100, 'Shot', [('Period', '1'), ('Clock', '5:32'), ('Team', 'A'), ('Result', 'Goal')], end=100.5))
    conflicts = []
    merge_csv_files([('m.xml', instant)], conflicts=conflicts)
    assert not any('clip' in c for c in conflicts), conflicts
