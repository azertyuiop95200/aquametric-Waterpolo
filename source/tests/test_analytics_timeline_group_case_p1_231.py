"""P1-231 : timeline XML dont un groupe est écrit avec deux graphies (« Player » / « player ») : un seul groupe.
Avant : la 2e graphie faisait une colonne non lue -> actions rejetées (« periode manquante ») ou sans joueuse."""
from analytics.app_bridge import merge_csv_files


def _instance(n, start, team, spell):
    labels = {'Action': 'Shot', 'Result': 'Goal' if n == 1 else 'Saved', 'Period': '1',
              'Clock': '7:00' if n == 1 else '6:00', 'Player': '7' if n == 1 else '3'}
    body = ''.join(f'<label><group>{spell(g)}</group><text>{t}</text></label>' for g, t in labels.items())
    return f'<instance><ID>{n}</ID><start>{start}</start><end>{start + 2}</end><code>{team}</code>{body}</instance>'


def test_group_spellings_merged():
    xml = ('<file><ALL_INSTANCES>' + _instance(1, 10, 'A', str) + _instance(2, 20, 'B', lambda g: g.lower() + ' ')
           + '</ALL_INSTANCES></file>')
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('t.xml', xml.encode())], conflicts=conflicts)
    assert errors == []
    assert [(r['equipe'], r['issue'], r['joueur']) for r in parsed] == [('A', 'but', '7'), ('B', 'arret', '3')]
    assert not any('non lues' in c for c in conflicts)
