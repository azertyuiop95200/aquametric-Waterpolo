"""P1-38 : section défense — duels / relances / actions défensives non codés = « – », jamais « 0/0 »."""
import re

from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue\n'


def _row(html, label):
    m = re.search(r'<tr><td>' + re.escape(label) + r'</td><td>(.*?)</td><td>(.*?)</td></tr>', html)
    assert m, label
    return m.groups()


def test_uncoded_duels_and_relances_show_dash():
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,but\n')
    assert _row(html, 'Duels gagnés') == ('–', '–')
    assert _row(html, 'Relances de la gardienne réussies') == ('–', '–')
    assert _row(html, 'Actions défensives (interc. + contres + duels gagnés)') == ('–', '–')


def test_coded_duels_keep_their_values():
    html, _ = generate_report(HEAD + '1,7:00,A,4,duel,gagne\n1,6:00,A,4,duel,perdu\n1,5:00,B,2,relance,reussie\n')
    a, b = _row(html, 'Duels gagnés')
    assert a.startswith('1/2') and b.startswith('0/0')
    assert _row(html, 'Relances de la gardienne réussies')[1].startswith('1/1')
    assert _row(html, 'Actions défensives (interc. + contres + duels gagnés)') == ('1', '0')


def test_counter_attack_goals_conceded_need_coded_possessions():
    # Calculé sur les possessions « contre_attaque » : sans possession codée, non mesuré (pas 0).
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,but\n')
    assert _row(html, 'Buts encaissés en contre-attaque') == ('–', '–')
