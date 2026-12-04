"""Import : types composés (« Man up goal », « Post », « Saved shot ») et « Kick out » (P2-54)."""
from analytics.app_bridge import merge_csv_files


def _one(ty, issue='', situation=''):
    text = f"periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,5,{ty},{issue},{situation}\n"
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)])
    return parsed, errors


def test_composite_shot_types_give_type_issue_and_situation():
    cases = {
        'Man up goal': ('tir', 'but', 'superiorite'), 'Power play goal': ('tir', 'but', 'superiorite'),
        'Penalty goal': ('tir', 'but', 'penalty'), 'Counter attack goal': ('tir', 'but', 'contre_attaque'),
        'Post': ('tir', 'poteau', 'jeu_place'), 'Saved shot': ('tir', 'arret', 'jeu_place'),
        'Shot off target': ('tir', 'hors_cadre', 'jeu_place'), 'Tir hors cadre': ('tir', 'hors_cadre', 'jeu_place'),
    }
    for ty, want in cases.items():
        parsed, errors = _one(ty)
        assert not errors, (ty, errors)
        assert (parsed[0]['type'], parsed[0]['issue'], parsed[0]['situation']) == want, ty


def test_composite_type_with_same_issue_or_situation_is_accepted():
    parsed, errors = _one('Man up goal', 'goal', '6v5')
    assert not errors and parsed[0]['situation'] == 'superiorite'


def test_contradictory_composite_type_is_rejected_not_guessed():
    for args in (('Man up goal', 'saved', ''), ('Penalty goal', '', '6v5'), ('Post', 'goal', '')):
        parsed, errors = _one(*args)
        assert not parsed and errors, args


def test_kick_out_and_lost_ball_synonyms():
    assert _one('Kick out')[0][0]['type'] == 'exclusion'
    assert _one('Lost ball')[0][0]['type'] == 'perte'
