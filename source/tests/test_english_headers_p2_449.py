"""P2-449 : en-têtes « Jersey », « Comments », « Remarks », « Opp GK » ignorés sans le dire, « Period # », « Quarter # »,
« Clock (remaining) » qui faisaient rejeter le fichier."""
import csv
import io

from analytics.app_bridge import merge_csv_files


def test_english_headers_read():
    text, _, errors, _ = merge_csv_files([('x.csv', 'Quarter #,Clock (remaining),Team,Jersey,Player,Event,Result,Opp GK,'
                                                    'Comments\n1,5:00,A,7,Dupont,Shot,Goal,1,lob\n')])
    assert not errors
    (row,) = csv.DictReader(io.StringIO(text))
    assert (row['periode'], row['chrono'], row['joueur'], row['nom'], row['gardienne'], row['note']) == \
        ('1', '5:00', '7', 'Dupont', '1', 'lob')


def test_period_number_and_remarks():
    text, _, errors, _ = merge_csv_files([('x.csv', 'Period #;Clock;Team;Jersey #;Event;Remarks\n3;2:00;B;5;Goal;rebound\n')])
    assert not errors
    (row,) = csv.DictReader(io.StringIO(text))
    assert (row['periode'], row['joueur'], row['note']) == ('3', '5', 'rebound')


def test_number_alone_still_not_a_cap():
    text, _, errors, _ = merge_csv_files([('x.csv', 'Period,Clock,Team,Number,Event\n1,5:00,A,7,Goal\n')])
    (row,) = csv.DictReader(io.StringIO(text))
    assert row['joueur'] == ''
