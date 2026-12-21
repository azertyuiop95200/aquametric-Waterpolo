"""P1-130 : un but sur penalty n'a jamais de passe décisive (feuilles World Aquatics / LEN), même si une joueuse est
codée en joueur2 du tir (souvent la provocatrice) — ni dans les totaux, ni par joueuse, ni dans la liste des buts."""
from analytics import box_score
from analytics.app_bridge import team_aliases
from analytics.events import compute, load_events
from analytics.report import build

PEN = """periode,chrono,equipe,joueur,type,issue,situation,joueur2
1,7:00,A,5,tir,but,penalty,3
1,6:00,A,6,tir,but,jeu_place,2
1,5:00,B,4,tir,but,penalty,8
"""


def _S():
    rows, err = load_events(PEN)
    assert not err
    return rows, compute(rows, team_names={'A': 'Nice', 'B': 'Lille'})


def test_penalty_goal_never_counts_an_assist():
    rows, S = _S()
    assert S['equipes']['A']['passes_decisives'] == 1
    assert S['joueuses'][('A', '2')]['passes_dec'] == 1
    assert S['joueuses'].get(('A', '3'), {}).get('passes_dec', 0) == 0
    assert [g['passeuse'] for g in S['timeline']] == ['', '2', '']


def test_team_with_only_penalty_passer_has_unknown_assists():
    _, S = _S()
    # Lille : seul but = penalty -> aucun but hors penalty, passes décisives ni mesurées à 0 ni inventées.
    assert S['equipes']['B']['passes_decisives'] == 0
    rows, err = load_events("periode,chrono,equipe,joueur,type,issue,situation,joueur2\n1,7:00,A,5,tir,but,penalty,3\n")
    S2 = compute(rows)
    assert S2['passes_dec_mesurees'] is False


def test_penalty_passer_flagged_in_consistency_and_report():
    rows, S = _S()
    msgs = [m for m in S['coherence'] if 'sur penalty cod' in m]
    assert len(msgs) == 2 and 'Nice : 1 but sur penalty codé avec une passeuse' in msgs[0]
    html = build(S, events=rows)
    assert 'sur penalty codé avec une passeuse' in html


def test_box_score_comparison_ignores_penalty_passer():
    rows, _ = _S()
    sheet = "Bonnet,Equipe,Passes dec.\n3,Nice,0\n2,Nice,1\n"
    parsed, err = box_score.parse_files([('feuille.csv', sheet)], team_aliases('Nice', 'Lille'))
    assert parsed and not err
    msgs = box_score.compare_with_coding(parsed, rows, {'A': 'Nice', 'B': 'Lille'})
    assert not any('#3' in m for m in msgs), msgs
