"""P1-210 : un but codé « contre_attaque » sur la seule ligne de tir apparaît dans « par situation » (1/1) ; la ligne
« Buts encaissés en contre-attaque » et l'export « Buts en contre-attaque » ne doivent plus dire « non codé »."""
import re

from analytics import events as ev, stats_export as sx
from analytics.cli import generate_report
from analytics.pool import Pool

CSV = ("periode,chrono,equipe,joueur,type,issue,situation\n"
       "1,6:40,A,5,tir,but,jeu_place\n"
       "2,4:00,B,7,tir,but,contre_attaque\n"
       "3,3:00,A,9,tir,arret,contre_attaque\n")


def _stats(text):
    rows, errors = ev.load_events(text)
    assert errors == []
    return ev.compute(rows, Pool.for_category('femmes'), {'A': 'Lyon', 'B': 'Nice'})


def test_export_counts_ca_goals_from_shots_but_not_ca_count():
    lines = dict(l.split(',', 1) for l in sx.teams_csv(_stats(CSV)).splitlines()[1:])
    assert lines['Buts en contre-attaque'] == '0,1'
    assert lines['Contre-attaques'] == ','  # le NOMBRE de contre-attaques exige des possessions (P1-84)


def test_report_defense_row_shows_ca_goals_conceded():
    html, _ = generate_report(CSV, team_names=('Lyon', 'Nice'))
    row = re.search(r'Buts encaissés en contre-attaque</td><td>([^<]*)</td><td>([^<]*)</td>', html)
    assert row.groups() == ('1', '0')


def test_without_any_ca_situation_goals_stay_unmeasured():
    text = CSV.replace('contre_attaque', 'jeu_place')
    lines = dict(l.split(',', 1) for l in sx.teams_csv(_stats(text)).splitlines()[1:])
    assert lines['Buts en contre-attaque'] == ','
    html, _ = generate_report(text)
    row = re.search(r'Buts encaissés en contre-attaque</td><td>([^<]*)</td><td>([^<]*)</td>', html)
    assert row.groups() == ('–', '–')
