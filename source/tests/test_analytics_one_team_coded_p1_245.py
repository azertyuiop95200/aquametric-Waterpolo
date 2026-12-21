"""P1-245 : codage d'une seule équipe (≥ 20 actions de Lyon, aucune de Nice) -> score, buts encaissés, surnombres et
arrêts de la gardienne de Lyon non mesurés ; jamais « 5 – 0 », « Nice jamais en tête » ni « supériorité 0/2 »."""
from analytics.cli import generate_report
from analytics import events as ev
from analytics.pool import Pool
from analytics.stats_export import periods_csv, teams_csv

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _one_team_csv(n=24):
    lines = []
    issues = ['but', 'arret', 'hors_cadre', 'contre']
    for i in range(n):
        p, sec = 1 + i // 6, 470 - (i % 6) * 70
        kind = ('tir', issues[i % 4]) if i % 3 else ('exclusion', '')
        lines.append(f"{p},{sec // 60}:{sec % 60:02d},A,{2 + i % 10},{kind[0]},{kind[1]},")
    return HEAD + '\n'.join(lines) + '\n'


def _stats(text):
    rows, errors = ev.load_events(text)
    assert not errors
    return ev.compute(rows, Pool.for_category('femmes'), {'A': 'Lyon', 'B': 'Nice'})


def test_one_team_coding_flags_the_other_team_and_hides_dependent_numbers():
    text = _one_team_csv()
    S = _stats(text)
    assert S['equipes_non_codees'] == ['B']
    goals = S['equipes']['A']['buts']
    html, _ = generate_report(text, team_names=('Lyon', 'Nice'))
    assert f'<span class="num">{goals} – ?</span>' in html
    assert 'id="equipeNonCodee"' in html and 'id="scoreNonCode"' in html
    assert 'jamais en tête' not in html and 'convertit' not in html
    assert 'supériorité</div><div class="v">–<' in html or 'supériorité</div><div class="v">–</div>' in html
    assert 'id="apresExclusion"' not in html


def test_one_team_coding_exports():
    S = _stats(_one_team_csv())
    team = {r.split(',')[0]: r.split(',')[1:] for r in teams_csv(S).strip().split('\n')}
    assert team['Buts'][0] != '' and team['Buts'][1] == ''
    assert team['Tirs'][1] == '' and team['Arrêts'] == ['', ''] and team['Supériorités (occasions)'] == ['', '']
    assert team['Exclusions commises'][0] != ''
    header, *rows = periods_csv(S).strip().split('\n')
    i = header.split(',').index('encaisses')
    assert all(r.split(',')[i] == '' for r in rows)


def test_short_extract_with_one_team_is_not_flagged():
    S = _stats(HEAD + '1,7:00,A,4,tir,but,superiorite\n')
    assert S['equipes_non_codees'] == []


def test_uncoded_team_shot_and_situation_blocks_say_not_coded():
    html, _ = generate_report(_one_team_csv(), team_names=('Lyon', 'Nice'))
    assert html.count('Aucune action codée (non mesuré).') >= 3  # par période, tirs, situations
    assert 'Nice — 0/0' not in html
