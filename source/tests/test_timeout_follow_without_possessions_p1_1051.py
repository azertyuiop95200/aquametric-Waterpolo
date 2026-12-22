"""P1-1051 : « temps mort suivi d'un tir » sans possessions codées — un tir d'une attaque SUIVANTE (perte, interception ou
tir adverse entre-temps) ne suit pas le temps mort."""
from analytics.events import load_events, compute, after_timeouts

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def run(lines):
    ev, err = load_events(HEAD + '\n'.join(lines) + '\n')
    assert not err
    return after_timeouts(ev)


def test_turnover_then_opponent_shot_breaks_the_follow():
    out = run(['1,5:00,A,,temps_mort,,', '1,4:55,A,4,perte,,', '1,4:45,B,6,tir,arret,jeu_place', '1,4:30,A,5,tir,but,jeu_place'])
    assert out['A'] == {'temps_morts': 1, 'suivis_tir': 0, 'suivis_but': 0, 'sans_tir_fin_periode': 0}


def test_opponent_interception_or_shot_alone_breaks_the_follow():
    assert run(['1,5:00,A,,temps_mort,,', '1,4:50,B,3,interception,,', '1,4:35,A,5,tir,but,jeu_place'])['A']['suivis_tir'] == 0
    assert run(['1,5:00,A,,temps_mort,,', '1,4:50,B,3,tir,hors_cadre,jeu_place', '1,4:35,A,5,tir,but,jeu_place'])['A']['suivis_tir'] == 0


def test_direct_follow_still_counted():
    out = run(['1,5:00,A,,temps_mort,,', '1,4:50,A,3,passe,reussie,', '1,4:40,A,5,tir,but,jeu_place', '1,4:20,B,3,tir,arret,jeu_place'])
    assert out['A']['suivis_tir'] == 1 and out['A']['suivis_but'] == 1
    # une perte de l'AUTRE équipe (ballon récupéré) ne casse rien ; une faute non plus
    out = run(['1,5:00,A,,temps_mort,,', '1,4:58,B,3,perte,,', '1,4:50,B,2,faute,,', '1,4:40,A,5,tir,arret,jeu_place'])
    assert out['A']['suivis_tir'] == 1


def test_compute_uses_it():
    ev, _ = load_events(HEAD + '1,5:00,A,,temps_mort,,\n1,4:55,A,4,perte,,\n1,4:45,B,6,tir,arret,jeu_place\n1,4:30,A,5,tir,but,jeu_place\n')
    S = compute(ev)
    key = next(k for k, v in S.items() if isinstance(v, dict) and 'A' in v and isinstance(v['A'], dict) and 'suivis_tir' in v['A'])
    assert S[key]['A']['suivis_tir'] == 0
