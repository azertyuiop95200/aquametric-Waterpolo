"""P2-1180 : rapport du dossier (export .zip, page d'analyse) d'un match avec prolongations et tirs au but : « périodes
1, 2, 3, 4, 5, 6 » et chronologie « P5 02:00 » / « PTAB 00:00 », alors que le rapport statistique dit « Prol. 1 » et
qu'une séance de tirs au but n'a pas de chrono. Mêmes libellés partout."""
from analytics.app_bridge import coding_summary
from services.unified_timeline import unified_timeline

H = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
CSV = H + ''.join(l + '\n' for l in [
    '1,7:00,A,5,tir,but,,,,,,', '4,1:00,B,4,tir,but,,,,,,', '5,2:00,A,7,tir,but,,,,,,', '6,1:00,B,3,tir,but,,,,,,',
    '9,0:00,A,5,tir,but,tirs_au_but,,,,,', '9,0:00,B,2,tir,arret,tirs_au_but,,,,,'])


def test_period_labels_name_overtimes():
    summary = coding_summary(CSV, names={'A': 'Lyon', 'B': 'Nice'})
    assert summary['periods'] == [1, 4, 5, 6]  # numéros inchangés (calculs, compatibilité)
    assert summary['period_labels'] == ['P1', 'P4', 'Prol. 1', 'Prol. 2']


def test_timeline_match_time_labels():
    summary = coding_summary(CSV, names={'A': 'Lyon', 'B': 'Nice'})
    rows = unified_timeline(coded=summary['timeline'], names={'A': 'Lyon', 'B': 'Nice'})['rows']
    times = [r['match_time'] for r in rows]
    assert 'P1 07:00' in times and 'Prol. 1 02:00' in times and 'Prol. 2 01:00' in times
    assert times.count('Tirs au but') == 2
    assert not any(t.startswith(('P5', 'P6', 'PTAB')) for t in times)
