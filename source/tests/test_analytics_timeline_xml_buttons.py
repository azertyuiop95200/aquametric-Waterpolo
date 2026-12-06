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


def test_period_segments_are_not_actions_and_date_the_actions_p2_139():
    raw = _xml(_instance(0, 'Q1', [], end=600),
               _instance(100, 'Shot', [('Clock', '5:32'), ('Team', 'A'), ('Result', 'Goal')], end=106),
               _instance(620, '2nd Quarter', [], end=1200),
               _instance(700, 'Shot', [('Clock', '6:00'), ('Team', 'B'), ('Result', 'Saved')], end=706),
               _instance(1300, 'Shot', [('Clock', '1:00'), ('Team', 'B'), ('Result', 'Saved')], end=1306))
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)], conflicts=conflicts)
    assert sorted((e['periode'], e['equipe']) for e in parsed) == [(1, 'A'), (2, 'B')]
    assert len(errors) == 1 and 'periode manquante' in errors[0], errors  # hors de tout segment : jamais devinée
    assert any('2 actions sans période datées par les segments' in c for c in conflicts), conflicts
    assert any('médiane 6 s' in c for c in conflicts), conflicts  # les segments ne comptent pas comme clips


def test_period_label_of_the_action_wins_over_the_segment():
    raw = _xml(_instance(0, 'Q1', [], end=600),
               _instance(100, 'Shot', [('Period', '2'), ('Clock', '5:32'), ('Team', 'A'), ('Result', 'Goal')]))
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)])
    assert not errors and parsed[0]['periode'] == 2


def test_period_label_contradicting_the_segment_is_reported():
    raw = _xml(_instance(0, 'Q1', [], end=600),
               _instance(100, 'Shot', [('Period', '2'), ('Clock', '5:32'), ('Team', 'A'), ('Result', 'Goal')]),
               _instance(200, 'Shot', [('Period', '1'), ('Clock', '4:00'), ('Team', 'B'), ('Result', 'Saved')]))
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)], conflicts=conflicts)
    assert not errors and sorted(e['periode'] for e in parsed) == [1, 2]  # le libellé est gardé
    hits = [c for c in conflicts if 'contredit le segment' in c]
    assert len(hits) == 1 and '1 action dont' in hits[0] and 'libellé 2, segment 1' in hits[0], conflicts
