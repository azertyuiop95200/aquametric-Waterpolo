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
    # P1-300 : duels codés pour A seulement -> ceux de B inconnus (« – »), pas « 0/0 » (A a perdu un duel contre B).
    assert a.startswith('1/2') and b == '–'
    assert _row(html, 'Relances de la gardienne réussies')[1].startswith('1/1')
    assert _row(html, 'Actions défensives (interc. + contres + duels gagnés)') == ('1 (hors interceptions, contres : non codés)',
                                                                                   '–')  # P1-160, P1-300


def test_counter_attack_goals_conceded_need_coded_possessions():
    # Calculé sur les possessions « contre_attaque » : sans possession codée, non mesuré (pas 0).
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,but\n')
    assert _row(html, 'Buts encaissés en contre-attaque') == ('–', '–')


def test_penalties_obtained_and_personal_fouls_not_coded_show_dash():
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,but\n')
    assert 'penalties obtenus</div><div class="v">–</div>' in html
    assert 'penalties obtenus</div><div class="v">0</div>' not in html
    html2, _ = generate_report(HEAD + '1,7:00,A,4,tir,but\n1,6:00,B,5,penalty_concede,\n')
    assert 'penalties obtenus</div><div class="v">1</div>' in html2


def _player_row(html):
    section = html[html.index('<section id="joueuses">'):]
    return re.search(r'#4</td>(.*?)</tr>', section).group(1)


def test_personal_fouls_column_dash_when_no_foul_type_coded():
    html, _ = generate_report(HEAD + '1,7:00,A,4,tir,but\n')
    row = _player_row(html)
    cells = re.findall(r'<td[^>]*>(.*?)</td>', row)
    # Min, Buts, Tirs, %, Passes déc., Excl. prov., Excl. com., F. perso
    assert cells[7] == '–'
    html2, _ = generate_report(HEAD + '1,7:00,A,4,tir,but\n1,6:00,A,4,exclusion,\n')
    cells2 = re.findall(r'<td[^>]*>(.*?)</td>', _player_row(html2))
    assert cells2[7] == '1'
