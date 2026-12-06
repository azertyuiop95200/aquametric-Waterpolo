"""P1-176 : buts / possession non affiché quand les buts dépassent les possessions pouvant finir par un but."""
from analytics.cli import generate_report
from analytics.events import compute, load_events

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _team(body, T='A'):
    rows, err = load_events(HEAD + body)
    assert not err
    S = compute(rows)
    return S['equipes'][T] if 'equipes' in S else S[T]


def test_goals_beyond_scoring_possessions_hide_ratio():
    body = ('1,7:00,A,4,possession,perte,jeu_place\n1,6:00,A,4,tir,but,jeu_place\n'
            '1,5:00,A,4,possession,perte,jeu_place\n1,4:00,A,5,tir,but,jeu_place\n')
    X = _team(body)
    assert X['buts_par_possession'] is None and X['buts_par_possession_incoherent'] == (2, 0)
    html, _ = generate_report(HEAD + body)
    assert 'class="sub bppIncoherent"' in html and '2 buts dans les périodes à possessions codées pour 0 possession pouvant' in html


def test_coherent_possessions_keep_ratio():
    body = '1,7:00,A,4,possession,but,jeu_place\n1,6:50,A,4,tir,but,jeu_place\n1,5:00,A,4,possession,perte,jeu_place\n'
    X = _team(body)
    assert X['buts_par_possession'] == 0.5 and X['buts_par_possession_incoherent'] is None
    html, _ = generate_report(HEAD + body)
    assert 'bppIncoherent' not in html


def test_shot_clock_and_period_end_possessions_cannot_score():
    body = ('1,7:00,A,4,possession,fin_30s,jeu_place\n1,6:00,A,4,tir,but,jeu_place\n'
            '1,0:20,A,4,possession,fin_periode,jeu_place\n')
    X = _team(body)
    assert X['buts_par_possession'] is None and X['buts_par_possession_incoherent'] == (1, 0)
