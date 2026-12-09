"""P1-303 : codage d'une seule équipe (Lyon) dont l'adversaire n'apparaît que par ses fautes commises (P1-301) :
les exclusions OBTENUES par Lyon (= exclusions commises de Nice, codées et réaffichées par P2-210) étaient « – »
(comparatif, tableau par période, equipes.csv, periodes.csv) — incohérent avec « Exclusions commises 1 » chez Nice."""
import csv
import io
import re

from analytics import events as ev
from analytics.report import build
from analytics.stats_export import periods_csv, teams_csv
from tests.test_analytics_one_team_fouls_only_p1_301 import HEAD, _csv


def _cmp_row(html, label):
    i = html.index('id="comparatif"')
    cmp = html[i:html.index('</section>', i)]
    div = next(d for d in cmp.split('<div class="cmp">') if f'>{label}' in d)
    return re.findall(r'<span>([^<]*)</span>', div)


def _S(extra):
    rows, errors = ev.load_events(_csv(extra))
    assert not errors
    return ev.compute(rows), rows


def test_coded_team_excl_obtained_shown():
    S, rows = _S("2,4:00,B,2,exclusion,,,7\n3,1:00,B,,temps_mort,,,\n")
    assert S['equipes_non_codees_fautes'] == ['B']
    html = build(S, events=rows)
    assert _cmp_row(html, 'Exclusions obtenues') == ['1', '–']
    assert _cmp_row(html, 'Arrêts gardienne')[0] == '–'  # le reste de P1-245 inchangé
    team = {r[0]: r[1:] for r in csv.reader(io.StringIO(teams_csv(S)))}
    assert team['Exclusions obtenues'] == ['1', ''] and team['Exclusions commises'][1] == '1'
    per = {(r['equipe'], r['periode']): r for r in csv.DictReader(io.StringIO(periods_csv(S)))}
    assert per[('Équipe A', '2')]['exclusions_obtenues'] == '1' and per[('Équipe A', '1')]['exclusions_obtenues'] == '0'


def test_fully_uncoded_opponent_still_unknown():
    rows, _ = ev.load_events(_csv(''))
    S = ev.compute(rows)
    assert S['equipes_non_codees'] == ['B'] and not S['equipes_non_codees_fautes']
    assert _cmp_row(build(S, events=rows), 'Exclusions obtenues') == ['–', '–']
    team = {r[0]: r[1:] for r in csv.reader(io.StringIO(teams_csv(S)))}
    assert team['Exclusions obtenues'] == ['', '']


def test_p2_211_coded_team_superiority_shown():
    S, rows = _S("2,4:00,B,2,exclusion,,,7\n2,3:55,A,5,possession,but,superiorite,\n2,3:50,A,5,tir,but,superiorite,\n")
    assert S['equipes_non_codees_fautes'] == ['B']
    html = build(S, events=rows)
    assert _cmp_row(html, 'Supériorité %') == ['100 %', '–']
    assert '1/1 · 100 %' in html  # tuile « supériorité » de l'équipe codée
    team = {r[0]: r[1:] for r in csv.reader(io.StringIO(teams_csv(S)))}
    assert team['Supériorités (occasions)'] == ['1', ''] and team['Buts en supériorité'] == ['1', '']
    assert team['Supériorité %'] == ['100', '']
    assert team['Buts encaissés en infériorité'] == ['', '']  # dépend des buts adverses : toujours inconnu
    assert _cmp_row(html, 'Arrêts %') == ['–', '–']
