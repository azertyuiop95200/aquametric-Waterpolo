"""P2-648 : vocabulaire réglementaire World Aquatics des sanctions dans la case type d'une feuille play-by-play :
« Violent Action » (= brutalité), « Ejection with substitution » (= EWS), « Contra foul » (= faute offensive),
cartons de l'entraîneur et inconduite écrite avec son exclusion / « Disrespect » (refusés avec la raison)."""
from analytics.app_bridge import merge_csv_files

HEADER = "periode,chrono,equipe,joueur,type,issue,situation\n"


def _merge(body):
    _, rows, errors, _ = merge_csv_files([("pbp.csv", (HEADER + body).encode())], conflicts=[])
    return rows, errors


def test_violent_action_is_brutality_exclusion_plus_penalty():
    for label in ("Violent Action", "Brutality Exclusion", "Exclusion with substitution - Brutality"):
        rows, errors = _merge(f"2,4:10,B,8,{label},,\n")
        assert errors == [], label
        assert [(r['equipe'], r['type']) for r in rows] == [('B', 'exclusion'), ('B', 'penalty_concede')], label
        assert all(r['note'].startswith('brutalité') for r in rows), label


def test_ejection_with_substitution_is_ews():
    rows, errors = _merge("2,4:10,A,3,Ejection with substitution,,\n")
    assert errors == []
    assert [(r['equipe'], r['type'], r['note']) for r in rows] == [('A', 'exclusion', 'exclusion avec remplacement')]


def test_contra_foul_is_offensive_foul_turnover():
    rows, errors = _merge("1,6:00,A,9,Contra Foul,,\n1,5:40,B,4,Contrafault,,\n1,5:20,A,2,Contra-foul,,\n")
    assert errors == []
    assert [(r['equipe'], r['type'], r['note']) for r in rows] == [
        ('A', 'perte', 'faute offensive'), ('B', 'perte', 'faute offensive'), ('A', 'perte', 'faute offensive')]


def test_coach_cards_and_misconduct_refused_with_reason():
    rows, errors = _merge("1,6:00,A,,Coach Yellow card,,\n1,5:40,B,,Yellow card - Coach,,\n"
                          "3,2:00,A,7,Exclusion - Misconduct,,\n3,1:00,B,6,Disrespect,,\n")
    assert rows == []
    assert len(errors) == 4
    assert all('type inconnu' not in e for e in errors)
    assert 'carton' in errors[0] and 'carton' in errors[1]
    assert 'inconduite' in errors[2] and 'inconduite' in errors[3]


def test_unrelated_labels_unchanged():
    rows, errors = _merge("1,6:00,A,9,Exclusion,,\n1,5:00,B,4,Offensive Foul,,\n1,4:00,A,1,Misconduct,,\n")
    assert [(r['type'], r.get('note', '')) for r in rows] == [('exclusion', ''), ('perte', 'faute offensive')]
    assert len(errors) == 1 and 'inconduite' in errors[0]
