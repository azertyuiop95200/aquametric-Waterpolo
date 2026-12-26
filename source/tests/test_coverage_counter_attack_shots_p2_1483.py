"""P2-1483 : tirs codés « contre_attaque » sans possession portant une situation (sonde du passage 555 : import de deux
fichiers de stats, page résultat et report.html). La couverture disait « manque : contre-attaques non codées » alors
que le rapport compte « 1 but codé en contre-attaque » : seul le NOMBRE de contre-attaques (occasions) manque."""
from analytics import events as ev
from analytics.advanced import coverage

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
FAMILY = 'Supériorité, infériorité, transitions'


def _need(body):
    rows, err = ev.load_events(HEAD + body)
    assert not err
    row = {r['famille']: r for r in coverage(rows)}[FAMILY]
    return row['statut'], row['prerequis']


def test_tir_en_contre_attaque_code_dit_ce_qui_manque_vraiment():
    status, need = _need('1,6:10,B,3,exclusion,,,,,,,\n1,6:00,A,7,tir,but,superiorite,,,,,\n'
                         '3,4:00,B,9,tir,but,contre_attaque,,,,,\n')
    assert status == 'Partiel'
    assert 'contre-attaques non codées' not in need
    assert 'nombre de contre-attaques non mesuré (1 tir codé en contre-attaque' in need


def test_sans_aucun_tir_en_contre_attaque_message_inchange():
    status, need = _need('1,6:10,B,3,exclusion,,,,,,,\n1,6:00,A,7,tir,but,superiorite,,,,,\n')
    assert status == 'Partiel'
    assert 'contre-attaques non codées (lignes « possession »' in need
