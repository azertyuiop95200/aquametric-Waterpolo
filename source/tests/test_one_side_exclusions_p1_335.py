"""P1-335 : exclusions codées pour une seule équipe (l'autre : aucune face à 6 ou plus).

Avant : « Bilan des exclusions favorable à Granville (+12) », « Exclusions commises 0 », « Rouen — supériorité 0/0 » et
« Fautes, exclusions ● Mesuré » sur un codage qui ne relevait que les exclusions obtenues par l'équipe suivie.
"""
from analytics import advanced, events as ev, stats_export
from analytics.cli import generate_report
from analytics.pool import Pool


def _csv(excl_b, excl_a=0, poss_excl=False):
    lines = ['periode,chrono,equipe,joueur,type,issue,situation']
    t = 470
    for p in (1, 2, 3, 4):
        for k in range(8):
            s = t - k * 55
            team = 'A' if k % 2 == 0 else 'B'
            lines.append(f'{p},{s // 60}:{s % 60:02d},{team},,possession,tir_rate,jeu_place')
            lines.append(f'{p},{(s - 12) // 60}:{(s - 12) % 60:02d},{team},{k + 2},tir,{"but" if k % 3 == 0 else "arret"},jeu_place')
    n = 0
    for p in (1, 2, 3, 4):
        for k in range(3):
            s = 440 - k * 110
            if n < excl_b:
                if poss_excl:
                    lines.append(f'{p},{s // 60}:{s % 60:02d},A,,possession,exclusion_obtenue,jeu_place')
                else:
                    lines.append(f'{p},{s // 60}:{s % 60:02d},B,{k + 5},exclusion,,')
                n += 1
    for i in range(excl_a):
        lines.append(f'{i % 4 + 1},1:{10 + i:02d},A,{i + 3},exclusion,,')
    return '\n'.join(lines) + '\n'


def _S(text):
    rows, errors = ev.load_events(text)
    assert not errors
    return rows, ev.compute(rows, Pool(), {'A': 'Granville', 'B': 'Rouen'})


def _team_line(S, label):
    return next(l for l in stats_export.teams_csv(S).splitlines() if l.startswith(label + ','))


def test_one_side_exclusions_are_not_reported_as_zero():
    text = _csv(12)
    rows, S = _S(text)
    assert S['exclusions_un_seul_cote'] == {'A': 12}
    assert _team_line(S, 'Exclusions commises') == 'Exclusions commises,,12'
    assert _team_line(S, 'Exclusions obtenues') == 'Exclusions obtenues,12,'
    assert _team_line(S, 'Buts encaissés en infériorité').startswith('Buts encaissés en infériorité,,')
    html, _ = generate_report(text, team_names=('Granville', 'Rouen'))
    assert 'Bilan des exclusions favorable' not in html
    assert "Exclusions codées d'un seul côté" in html and 'probablement non codées' in html
    assert 'Rouen — supériorité</div><div class="v">0/0' not in html
    fam = {r['famille']: r for r in advanced.coverage(rows)}
    assert fam['Fautes, exclusions, penalties']['statut'] == 'Partiel'
    assert 'une seule équipe' in fam['Fautes, exclusions, penalties']['prerequis']
    assert fam['Supériorité, infériorité, transitions']['statut'] == 'Partiel'


def test_exclusions_obtained_from_possessions_count_too():
    _, S = _S(_csv(7, poss_excl=True))
    assert S['exclusions_un_seul_cote'] == {'A': 7}


def test_below_threshold_or_both_sides_unchanged():
    for text in (_csv(advanced.EXCL_ONE_SIDE_MIN - 1), _csv(10, excl_a=1)):
        rows, S = _S(text)
        assert not S['exclusions_un_seul_cote']
        html, _ = generate_report(text, team_names=('Granville', 'Rouen'))
        assert "Exclusions codées d'un seul côté" not in html and 'Bilan des exclusions favorable' in html
        fam = {r['famille']: r for r in advanced.coverage(rows)}
        assert fam['Fautes, exclusions, penalties']['statut'] == 'Mesuré'
    _, S = _S(_csv(advanced.EXCL_ONE_SIDE_MIN - 1))
    assert _team_line(S, 'Exclusions commises') == f'Exclusions commises,0,{advanced.EXCL_ONE_SIDE_MIN - 1}'
