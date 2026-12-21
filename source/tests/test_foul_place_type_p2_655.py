"""P2-655 : lieu de la faute écrit dans la case type — entre parenthèses (« Exclusion (Centre) », « Exclusion
(Counterattack) ») comme après un tiret (P2-651) : lieu en note, jamais en situation ; même lecture pour la faute de
penalty (« Penalty Foul - Centre », « Centre Penalty Foul », « Penalty Drawn - Centre »). « Centre Penalty » (tir ou
faute ?) reste refusé ; « Exclusion (power play) » garde sa situation (P2-95)."""
from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _merge(body):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + body).encode())], conflicts=[])
    return rows, errors


def test_exclusion_place_in_parentheses_goes_to_note():
    rows, errors = _merge("1,7:00,A,5,Exclusion (Centre),,\n1,6:00,B,7,Exclusion (Counterattack),,\n"
                          "1,5:00,A,3,Exclusion Drawn (Centre),,\n1,4:00,B,2,Exclusion (power play),,\n")
    assert errors == []
    assert [(r['equipe'], r['joueur'], r['joueur2'], r['type'], r['situation'], r['note']) for r in rows] == [
        ('A', '5', '', 'exclusion', 'jeu_place', 'exclusion au centre'),
        ('B', '7', '', 'exclusion', 'jeu_place', 'exclusion en contre-attaque'),
        ('B', '', '3', 'exclusion', 'jeu_place', 'exclusion au centre'),
        ('B', '2', '', 'exclusion', 'superiorite', '')]


def test_penalty_foul_with_place():
    rows, errors = _merge("1,7:00,A,5,Penalty Foul - Centre,,\n1,6:00,A,6,Centre Penalty Foul,,\n"
                          "1,5:00,B,7,Penalty Foul (Centre),,\n1,4:00,A,9,Penalty Drawn - Centre,,\n"
                          "1,3:00,B,2,Counterattack Penalty Foul,,\n")
    assert errors == []
    assert [(r['equipe'], r['joueur'], r['joueur2'], r['type'], r['situation'], r['note']) for r in rows] == [
        ('A', '5', '', 'penalty_concede', 'jeu_place', 'penalty concédé au centre'),
        ('A', '6', '', 'penalty_concede', 'jeu_place', 'penalty concédé au centre'),
        ('B', '7', '', 'penalty_concede', 'jeu_place', 'penalty concédé au centre'),
        ('B', '', '9', 'penalty_concede', 'jeu_place', 'penalty concédé au centre'),
        ('B', '2', '', 'penalty_concede', 'jeu_place', 'penalty concédé en contre-attaque')]


def test_bare_penalty_with_place_stays_refused():
    rows, errors = _merge("1,7:00,A,5,Centre Penalty,,\n")
    assert rows == [] and len(errors) == 1
