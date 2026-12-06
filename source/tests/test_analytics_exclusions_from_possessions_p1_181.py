"""P1-181 : possessions « exclusion_obtenue » sans ligne « exclusion » : exclusions d'équipe comptées (minimum sûr)."""
import html as H

from analytics import events as ev, stats_export
from analytics.cli import generate_report
from analytics.consistency import checks

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
CSV = HEAD + ('1,8:00,A,,possession,exclusion_obtenue,jeu_place,,,,,\n1,7:40,A,,possession,tir_rate,superiorite,,,,,\n'
              '1,7:20,B,,possession,exclusion_obtenue,jeu_place,,,,,\n2,7:00,A,,possession,exclusion_obtenue,jeu_place,,,,,\n'
              '2,6:50,B,7,exclusion,,,,,,,\n')


def test_team_exclusions_counted_from_possession_outcomes_per_period():
    rows, _ = ev.load_events(CSV)
    S = ev.compute(rows)
    A, B = S['equipes']['A'], S['equipes']['B']
    # P1 : 1 possession (pas de ligne) ; P2 : 1 possession ET 1 ligne = la même exclusion -> 2, jamais 3.
    assert A['exclusions_obtenues'] == 2 and B['exclusions_commises'] == 2
    assert B['exclusions_obtenues'] == 1 and A['exclusions_commises'] == 1
    assert S['exclusions_mesurees'] is True


def test_report_no_longer_says_not_coded_next_to_possession_exclusions():
    csv = HEAD + '1,8:00,A,,possession,exclusion_obtenue,jeu_place,,,,,\n1,7:40,B,,possession,perte,jeu_place,,,,,\n'
    text = H.unescape(generate_report(csv, team_names=('Lyon', 'Nice'))[0])
    assert 'Exclusions obtenues (non codé)' not in text
    rows, _ = ev.load_events(csv)
    S = ev.compute(rows)
    team_csv = stats_export.teams_csv(S)
    line = next(li for li in team_csv.splitlines() if li.startswith('Exclusions obtenues'))
    assert line.replace(';', ',').split(',')[1:3] == ['1', '0']
    msg = [m for m in checks(rows) if 'exclusion_obtenue' in m]
    assert msg and "comptées d'après les possessions" in msg[0] and 'fautes personnelles sous-comptées' in msg[0]


def _status(rows, fam_start):
    return next(r['statut'] for r in rows if r['famille'].startswith(fam_start))


def test_fouls_family_partial_without_any_exclusion_p1_182():
    from analytics.advanced import coverage
    fouls_only, _ = ev.load_events(HEAD + '1,7:00,A,4,faute,,,,,,,\n1,6:00,B,5,tir,but,penalty,,,,,\n')
    assert _status(coverage(fouls_only), 'Fautes') == 'Partiel'
    with_excl, _ = ev.load_events(HEAD + '1,7:00,A,4,faute,,,,,,,\n1,6:30,A,4,exclusion,,,,,,,\n')
    assert _status(coverage(with_excl), 'Fautes') == 'Mesuré'
    poss_only, _ = ev.load_events(HEAD + '1,7:00,A,,possession,exclusion_obtenue,jeu_place,,,,,\n')
    assert _status(coverage(poss_only), 'Fautes') == 'Mesuré'
