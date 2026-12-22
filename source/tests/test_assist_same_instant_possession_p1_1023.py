"""P1-1023 : passe décisive déduite même quand la possession adverse suivante est codée à la seconde du but."""
from analytics.events import compute, load_events

HEAD = 'periode,chrono,equipe,joueur,joueur2,type,issue,situation\n'


def _assists(body):
    ev, err = load_events(HEAD + body)
    assert not err
    S = compute(ev)
    return {k: v.get('passes_dec', 0) for k, v in S['joueuses'].items() if v.get('passes_dec')}, ev


def test_assist_kept_with_opponent_restart_at_goal_second():
    a, ev = _assists('1,7:00,A,,,possession,but,\n'
                     '1,6:42,A,4,9,passe,reussie,\n'
                     '1,6:40,A,9,,tir,but,\n'
                     '1,6:40,B,,,possession,perte,\n'
                     '1,6:20,B,3,,perte,,\n')
    assert a == {('A', '4'): 1}
    g = next(e for e in ev if e['type'] == 'tir')
    assert g['passeuse_deduite'] and g['joueur2'] == '4'


def test_other_line_between_pass_and_goal_still_blocks():
    a, _ = _assists('1,6:42,A,4,9,passe,reussie,\n'
                    '1,6:41,B,2,,faute,,\n'
                    '1,6:40,A,9,,tir,but,\n'
                    '1,6:40,B,,,possession,,\n')
    assert a == {}


def test_own_team_possession_at_goal_second_not_skipped():
    # possession de la MÊME équipe à la seconde du but : jamais sautée (cas inchangé)
    a, _ = _assists('1,6:42,A,4,9,passe,reussie,\n'
                    '1,6:40,A,,,possession,but,\n'
                    '1,6:40,A,9,,tir,but,\n')
    assert a == {}
