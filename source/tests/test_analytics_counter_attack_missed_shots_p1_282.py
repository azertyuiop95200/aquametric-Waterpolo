"""P1-282 : un tir codé « contre_attaque » raté / arrêté / contré suppose une contre-attaque. Avant, seuls les buts en
contre-attaque relevaient le nombre de contre-attaques : « Contre-attaques 0 » et « converties 0/0 » s'affichaient à
côté d'un tir arrêté en contre-attaque (possessions codées, situation saisie sur le tir seulement)."""
import re

from analytics.advanced import counter_attack_shots
from analytics.cli import generate_report
from analytics.events import compute, load_events

HEAD = "periode,chrono,equipe,joueur,type,issue,situation\n"
BODY = ("1,8:00,A,,possession,but,jeu_place\n"
        "1,7:40,A,4,tir,but,jeu_place\n"
        "1,7:40,B,,possession,perte,contre_attaque\n"
        "1,7:10,B,7,perte,,\n"
        "1,7:10,A,,possession,tir_rate,jeu_place\n"
        "1,7:00,A,5,tir,arret,contre_attaque\n"
        "1,6:55,A,5,tir,poteau,contre_attaque\n"   # rebond : même attaque
        "1,6:50,B,,possession,tir_rate,jeu_place\n"
        "1,6:30,B,8,tir,hors_cadre,jeu_place\n"
        "1,6:20,A,,possession,tir_rate,jeu_place\n"
        "1,6:10,A,6,tir,contre,contre_attaque\n")   # nouvelle attaque (action adverse entre-temps)


def _S(body):
    rows, err = load_events(HEAD + body)
    assert not err, err
    return compute(rows)


def test_missed_counter_attack_shots_floor_the_count():
    S = _S(BODY)
    A = S['equipes']['A']
    assert A['contre_attaques'] == 2 and A['contre_attaques_buts'] == 0
    assert A['transitions']['contre_attaques'] == 2
    B = S['equipes']['B']
    assert B['contre_attaques'] == 1  # possession contre_attaque codée, inchangé


def test_order_independent():
    lines = BODY.strip().split('\n')
    assert _S('\n'.join(lines[::-1]) + '\n')['equipes']['A']['contre_attaques'] == 2


def test_grouping_rebound():
    rows, _ = load_events(HEAD + BODY)
    S = compute(rows)
    assert len(counter_attack_shots(rows, 'A')) == 2


def test_report_no_zero_beside_counter_attack_shot():
    html, err = generate_report(HEAD + BODY, team_names=('Nice', 'Lille'))
    assert not err
    text = ' '.join(re.sub(r'<[^>]+>', ' ', html).split())
    assert 'Nice — contre-attaques converties 0/2' in text
    assert 'Nice — contre-attaques converties 0/0' not in text
