"""P1-891 : une joueuse de CHAQUE équipe exclue au même instant = égalité numérique (World Aquatics, art. 10.9) : fautes
comptées, mais aucune occasion de supériorité, aucun repère « suivi d'un but », temps de possession non remis.
P3-890 : bonnets de gardienne depuis 2025."""
import pytest

from analytics import advanced
from analytics.cli import generate_report
from analytics.events import compute, load_events
from analytics.rules import RULES_2025, RULES_BEFORE_2025, rules_note

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,note\n'
PAIR = ['1,7:00,A,3,exclusion,,,', '1,7:00,B,4,exclusion,,,']
GOAL = '1,6:50,A,5,tir,but,jeu_place,'


def _load(rows):
    events, errors = load_events(HEAD + '\n'.join(rows) + '\n')
    assert not errors
    return events


def _stats(rows, rules=RULES_2025):
    return compute(_load(rows), rules=rules)


def _sup(S, team='A'):
    x = S['equipes'][team]
    return x['sup_buts'], x['sup_occasions'], x['inf_occasions']


@pytest.mark.parametrize('rules', [RULES_2025, RULES_BEFORE_2025])
def test_no_power_play_for_either_team(rules):
    S = _stats(PAIR + [GOAL], rules)
    assert _sup(S, 'A') == (0, 0, 0) and _sup(S, 'B') == (0, 0, 0)
    for T in 'AB':
        x = S['equipes'][T]
        assert (x['exclusions_commises'], x['exclusions_obtenues']) == (1, 1)  # fautes toujours comptées
        assert x['par_periode'][1]['sup_occasions'] == 0 and not x['sup_buts_inconnus']
    assert S['joueuses'][('A', '3')]['fautes_perso'] == S['joueuses'][('B', '4')]['fautes_perso'] == 1
    assert S['exclusions_simultanees'] == 1 and S['apres_exclusion'] is None
    assert [(f['simultanee'], f['but_adverse_20s']) for f in S['fautes_graves']] == [(True, False)] * 2


def test_other_exclusions_still_open_power_plays():
    S = _stats(PAIR + [GOAL, '2,7:00,B,6,exclusion,,,', '2,6:50,A,5,tir,but,superiorite,', '3,5:00,A,8,exclusion,,,'])
    assert _sup(S, 'A') == (1, 1, 1) and S['equipes']['A']['sup_pct'] == 100
    assert S['apres_exclusion']['A']['exclusions'] == 1 and S['apres_exclusion']['A']['suivies_but'] == 1


def test_two_against_one_leaves_one_power_play():
    S = _stats(PAIR + ['1,7:00,B,9,exclusion,,,'])
    assert _sup(S, 'A') == (0, 1, 0) and S['exclusions_simultanees'] == 1


@pytest.mark.parametrize('second', ['1,6:59,B,4,exclusion,,,', '2,7:00,B,4,exclusion,,,', '1,7:00,A,4,exclusion,,,',
                                    '1,7:00,B,4,exclusion,,,brutalité'])
def test_not_simultaneous(second):
    S = _stats([PAIR[0], second])
    assert S['exclusions_simultanees'] == 0
    assert sum(S['equipes'][T]['sup_occasions'] for T in 'AB') == 2


def test_shot_clock_is_not_reset():
    base = ['1,7:30,A,,possession,tir_rate,jeu_place,']
    shot = ['1,6:50,A,5,tir,arret,jeu_place,']  # 40 s après le début de la possession

    def unlinked(excl):
        return advanced.shot_timing(_load(base + excl + shot), 'A')['non_rattaches']
    assert unlinked(PAIR[1:]) == 0  # exclusion adverse seule : 18 s de plus, tir régulier (P1-889)
    assert unlinked(PAIR) == 1


def test_consistency_no_longer_reads_a_pair_as_a_man_up():
    lone = '2,3:00,B,9,exclusion,,,'
    msgs = ' '.join(_stats(PAIR + [lone, '1,6:50,A,5,tir,arret,jeu_place,'])['coherence'])
    assert 'supériorité probable' not in msgs
    msgs = ' '.join(_stats(PAIR + [lone, '1,6:50,A,5,tir,arret,superiorite,'])['coherence'])
    assert 'pour 0 supériorité codée' in msgs


def test_report_says_it():
    html = generate_report(HEAD + '\n'.join(PAIR + [GOAL]), rules=RULES_2025)
    html = html[0] if isinstance(html, tuple) else html
    assert 'id="exclusionsSimultanees"' in html and '1 exclusion simultanée (' in html
    assert html.count('exclusion simultanée des deux équipes (pas de supériorité)') == 2
    html = generate_report(HEAD + '\n'.join([PAIR[0], GOAL]), rules=RULES_2025)
    assert 'simultan' not in (html[0] if isinstance(html, tuple) else html)


def test_goalkeeper_caps_since_2025():
    def msgs(rules, cap):
        return ' '.join(_stats([f'1,7:00,A,{cap},perte,,,'], rules)['coherence'])
    assert "le 15 n'existe que pour une 3e gardienne" in msgs(RULES_2025, 15)
    assert '3e gardienne' not in msgs(RULES_BEFORE_2025, 15) and '3e gardienne' not in msgs(RULES_2025, 16)
    assert 'bonnet rouge de 2 à 14' in msgs(RULES_2025, 'GB') and 'bonnet rouge' not in msgs(RULES_BEFORE_2025, 'GB')


def test_rules_sentence_names_no_single_season():
    assert 'depuis juillet 2025' in rules_note('2026-11-14') and '2025-2026' not in rules_note('2026-11-14')
