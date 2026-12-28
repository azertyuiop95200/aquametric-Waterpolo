"""P3-1578 : timeline à temps vidéo seul AVEC la période (étiquette « Period » Sportscode, colonne « Quart ») : la note
d'import disait « temps vidéo seul, sans quart ni chrono » (sonde du passage 595, `--sans-chrono`)."""
from analytics import untimed_journal
from analytics.app_bridge import team_aliases

ALIASES = team_aliases('Granville', 'Cherbourg')


def _xml(with_period):
    def inst(i, start, period, team):
        lab = (f'<label><group>Period</group><text>Q{period}</text></label>' if with_period else '')
        lab += f'<label><group>Team</group><text>{team}</text></label><label><group>Result</group><text>Goal</text></label>'
        return f'<instance><ID>{i}</ID><start>{start}</start><end>{start + 5}</end><code>Shot</code>{lab}</instance>'
    return ('<file><ALL_INSTANCES>' + inst(1, 30, 1, 'Granville') + inst(2, 150, 2, 'Cherbourg')
            + '</ALL_INSTANCES></file>').encode()


def test_note_dit_la_periode_connue():
    found = untimed_journal.read([('Match.xml', _xml(True))], ALIASES, loose=('minute', 'video'))
    note = found['notes'][0]
    assert note.startswith('temps vidéo seul, avec la période mais sans chrono : 2 actions'), note
    assert 'sans quart' not in note


def test_note_sans_periode_inchangee():
    found = untimed_journal.read([('Match.xml', _xml(False))], ALIASES, loose=('minute', 'video'))
    assert found['notes'][0].startswith('temps vidéo seul, sans quart ni chrono : 2 actions'), found['notes'][0]
