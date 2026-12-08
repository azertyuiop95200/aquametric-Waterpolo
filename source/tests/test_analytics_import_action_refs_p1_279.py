"""P1-279 : rejets d'un export XML / JSON — l'action du fichier d'origine est citée, pas seulement la ligne interne.

Avant : « Q1.xml, ligne 2 : chrono invalide » ; la « ligne 2 » était celle du CSV intermédiaire (actions XML triées par
début vidéo), introuvable dans la timeline."""
from analytics.app_bridge import group_rejections, merge_csv_files, team_aliases


def _instance(n, start, code, labels):
    lab = ''.join(f'<label><group>{g}</group><text>{t}</text></label>' for g, t in labels)
    return f'<instance><ID>{n}</ID><start>{start}</start><end>{start + 4}</end><code>{code}</code>{lab}</instance>'


def test_xml_rejection_names_the_timeline_action_sorted_by_start():
    # L'action n° 1 (début 90 s) est triée APRÈS l'action n° 2 (début 10 s) : ligne 3 du CSV intermédiaire.
    raw = ('<file><ALL_INSTANCES>'
           + _instance(1, 90, 'Lyon Shot', [('Period', '1'), ('Clock', '99:00'), ('Result', 'Goal')])
           + _instance(2, 10, 'Nice Shot', [('Period', '1'), ('Clock', '7:30'), ('Result', 'Goal')])
           + '</ALL_INSTANCES></file>').encode()
    _, parsed, errors, _ = merge_csv_files([('m.xml', raw)], aliases=team_aliases('Lyon', 'Nice'))
    assert [e['equipe'] for e in parsed] == ['B']
    assert len(errors) == 1 and 'ligne 3 (action n° 1, début 90 s)' in errors[0], errors


def test_json_rejection_names_the_object_number():
    raw = (b'[{"period":1,"clock":"7:00","team":"A","type":"tir","result":"but"},'
           b'{"period":1,"clock":"7:00","team":"Z","type":"tir","result":"but"}]')
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)])
    assert len(parsed) == 1
    assert len(errors) == 1 and 'ligne 3 (action n° 2)' in errors[0], errors


def test_csv_rejection_unchanged_and_grouping_still_works():
    _, _, errors, _ = merge_csv_files([('x.csv', b'periode,chrono,equipe,type,issue\n1,5:00,Z,tir,but\n')])
    assert errors and errors[0].startswith('x.csv, ligne 2 : '), errors
    grouped = group_rejections([f'm.xml, ligne {n} (action n° {n + 3}) : motif' for n in range(2, 6)])
    assert grouped == ['m.xml, 4 lignes (2, 3, 4, 5) : motif']
