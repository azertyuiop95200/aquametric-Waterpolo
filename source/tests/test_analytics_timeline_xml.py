"""Import des timelines XML d'outils de découpage vidéo (Sportscode, Nacsport) — P2-65."""
from analytics.app_bridge import merge_csv_files
from analytics.timeline_xml import is_timeline_xml, timeline_to_csv


def _instance(start, code, labels, end=None):
    lab = ''.join(f'<label>{"<group>%s</group>" % g if g else ""}<text>{t}</text></label>' for g, t in labels)
    return (f'<instance><ID>1</ID><start>{start}</start><end>{end if end is not None else start + 5}</end>'
            f'<code>{code}</code>{lab}</instance>')


def _xml(*instances):
    return ('<?xml version="1.0" encoding="utf-8"?>\n<file><SESSION_INFO><start_time>x</start_time></SESSION_INFO>'
            '<ALL_INSTANCES>' + ''.join(instances) + '</ALL_INSTANCES><ROWS></ROWS></file>').encode('utf-8')


def test_sportscode_timeline_with_period_and_clock_is_imported():
    raw = _xml(
        _instance(412.5, 'Shot', [('Period', 'Q2'), ('Clock', '5:12'), ('Team', 'Nice'), ('Player', '7'),
                                  ('Result', 'Goal'), ('Situation', '6v5')]),
        _instance(30.0, 'Shot', [('Period', '1'), ('Clock', '7:40'), ('Team', 'Granville'), ('Player', '4'),
                                 ('Result', 'Saved')]),
        _instance(95.0, 'Exclusion', [('Period', '1'), ('Clock', '6:02'), ('Team', 'Nice'), ('Player', '3'),
                                      (None, 'arbitre côté tribune')]),
    )
    assert is_timeline_xml(raw)
    from analytics.app_bridge import team_aliases
    _, parsed, errors, _ = merge_csv_files([('match.xml', raw)], aliases=team_aliases('Granville', 'Nice'))
    assert not errors, errors
    got = [(e['periode'], e['equipe'], e['joueur'], e['type'], e['issue'], e['situation'], e['video_s']) for e in parsed]
    assert (2, 'B', '7', 'tir', 'but', 'superiorite', 412.5) in got
    assert (1, 'A', '4', 'tir', 'arret', 'jeu_place', 30.0) in [g[:5] + ('jeu_place' if not g[5] else g[5], g[6])
                                                               for g in got]
    excl = next(e for e in parsed if e['type'] == 'exclusion')
    assert 'arbitre' in excl['note']


def test_button_per_team_puts_code_in_team_column():
    raw = _xml(_instance(10, 'A', [('Period', '1'), ('Clock', '7:50'), ('Action', 'Turnover'), ('Player', '9')]))
    _, parsed, errors, _ = merge_csv_files([('t.xml', raw)])
    assert not errors, errors
    assert parsed[0]['equipe'] == 'A' and parsed[0]['type'] == 'perte'


def test_timeline_without_period_and_clock_is_refused_with_explanation():
    raw = _xml(_instance(10, 'Shot', [('Team', 'A'), ('Result', 'Goal')]))
    _, parsed, errors, _ = merge_csv_files([('timeline.xml', raw)])
    assert not parsed
    assert any('periode' in e and 'chrono' in e and 'jamais déduits du temps vidéo' in e for e in errors), errors


def test_period_from_file_name_still_requires_clock():
    raw = _xml(_instance(10, 'Shot', [('Clock', '7:00'), ('Team', 'A'), ('Result', 'Goal')]))
    _, parsed, errors, _ = merge_csv_files([('Q3.xml', raw)])
    assert not errors, errors
    assert parsed[0]['periode'] == 3 and parsed[0]['video_s'] == 10.0


def test_conflicting_values_in_one_group_are_rejected_not_chosen():
    raw = _xml(_instance(10, 'Shot', [('Period', '1'), ('Clock', '7:00'), ('Team', 'A'), ('Player', '5'),
                                      ('Player', '7'), ('Result', 'Goal')]))
    rejects = []
    timeline_to_csv(raw, rejects)
    assert rejects and 'Player' in rejects[0] and '5, 7' in rejects[0]
    _, parsed, errors, _ = merge_csv_files([('x.xml', raw)])
    assert not parsed and any('plusieurs valeurs' in e for e in errors)


def test_doctype_and_entities_are_refused():
    raw = (b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]><file><instance><start>1</start>'
           b'<code>&lol;</code></instance></file>')
    _, parsed, errors, _ = merge_csv_files([('evil.xml', raw)])
    assert not parsed and any('DOCTYPE' in e for e in errors)


def test_csv_is_not_taken_for_xml_and_broken_xml_is_reported():
    assert not is_timeline_xml(b'periode,chrono,equipe,type\n1,7:00,A,tir\n')
    _, parsed, errors, _ = merge_csv_files([('cut.xml', b'<file><instance><start>1</start>')])
    assert not parsed and any('XML illisible' in e for e in errors)


def test_note_group_keeps_button_name_and_ungrouped_labels():
    # Groupe « Note » + type et équipe donnés par des groupes : le bouton n'a pas de colonne propre -> ajouté à la note.
    raw = _xml(_instance(20, 'Contre rapide', [('Period', '1'), ('Clock', '7:30'), ('Team', 'A'), ('Action', 'Turnover'),
                                               ('Note', 'passe ratée'), (None, 'côté tribune')]))
    csv_text = timeline_to_csv(raw)
    assert 'Contre rapide' in csv_text and 'côté tribune' in csv_text and 'passe ratée' in csv_text
    _, parsed, errors, _ = merge_csv_files([('t.xml', raw)])
    assert not errors, errors
    note = parsed[0]['note']
    assert 'Contre rapide' in note and 'passe ratée' in note and 'côté tribune' in note
