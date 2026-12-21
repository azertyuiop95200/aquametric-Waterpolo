"""P1-1000 : sonde des chronos de journal. « 00:07:15,3 » (h:mm:ss d'un tableur avec la virgule décimale française) : avant,
« chrono illisible », ligne refusée, but compris. Lu 7:15.3. Les écritures ambiguës restent refusées avec leur raison."""
import csv
import io

from analytics.app_bridge import _clock_label
from tests.test_match_in_several_sheets_p0_944 import _import, client  # noqa: F401  (fixture)


def test_labels():
    assert _clock_label('00:07:15,3') == '7:15.3'
    assert _clock_label('00:07:15.3') == '7:15.3'
    assert _clock_label('7:30:00') == '7:30'
    assert _clock_label('1:02:30,5') == '1:02:30,5'  # vraie durée en heures : laissée, refusée ensuite
    for raw in ("7'15", '7 min 15', '7m15', '0:07:15', "07'15''"):
        assert _clock_label(raw) == '7:15'


def test_journal(client):  # noqa: F811
    journal = 'Quart;Chrono;Équipe;Bonnet;Action\n1;00:07:15,3;Granville;5;But\n2;6:00;Cherbourg;4;But\n'
    found, _ = _import(client, [('j.csv', journal)])
    actions = list(csv.DictReader(io.StringIO(found['actions'])))
    assert [(a['periode'], a['chrono'], a['type'], a['issue']) for a in actions] == [('1', '7:15.3', 'tir', 'but'), ('2', '6:00', 'tir', 'but')]
    found, page = _import(client, [('j.csv', journal.replace('00:07:15,3', '7.15'))])
    assert len(list(csv.DictReader(io.StringIO(found['actions'])))) == 1
    assert 'ambigu' in page
