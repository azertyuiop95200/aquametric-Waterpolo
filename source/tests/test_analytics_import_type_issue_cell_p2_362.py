"""P2-362 : tir et issue dans la MÊME case de type (« Shot - Goal », « Shot (Goal) », « Tir : arrêt », « Penalty - Missed »)
: avant, « type inconnu 'shot_goal' » et la ligne perdue (un but en moins au score). Lu seulement quand la 1ʳᵉ partie est un
tir (ou un penalty) et la 2ᵉ une issue de tir connue ; colonne issue contradictoire = jamais tranché."""
import json

from analytics.app_bridge import merge_csv_files


def _rows(cells):
    text = "Period,Clock,Team,Cap,Event,Result\n" + "".join(f"1,{7 - i}:00,A,4,{t},{r}\n" for i, (t, r) in enumerate(cells))
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)])
    return [(e['type'], e['issue'], e['situation']) for e in parsed], errors


def test_shot_and_outcome_in_one_cell_are_read():
    parsed, errors = _rows([("Shot - Goal", ""), ("Shot (Saved)", ""), ("Tir : arrêt", ""), ("Shot / Post", ""),
                            ("Tir – hors cadre", ""), ("Shot - Goal (6x5)", ""), ("Shot - Goal", "Goal")])
    assert not errors, errors
    assert parsed == [('tir', 'but', 'jeu_place'), ('tir', 'arret', 'jeu_place'), ('tir', 'arret', 'jeu_place'),
                      ('tir', 'poteau', 'jeu_place'), ('tir', 'hors_cadre', 'jeu_place'),
                      ('tir', 'but', 'superiorite'), ('tir', 'but', 'jeu_place')]


def test_penalty_with_outcome_in_one_cell_is_a_penalty_shot():
    parsed, errors = _rows([("Penalty - Missed", ""), ("Penalty (Goal)", "")])
    assert not errors and parsed == [('tir', 'hors_cadre', 'penalty'), ('tir', 'but', 'penalty')]


def test_contradictions_and_unknown_halves_are_never_guessed():
    parsed, errors = _rows([("Shot - Goal", "Saved"), ("Shot - Dupont", "Goal"), ("Pass - Goal", ""),  # « Shot - Man up » : lu depuis P2-364
                           
                            ("Exclusion - Goal", "")])
    assert parsed == [] and len(errors) == 4, (parsed, errors)


def test_known_types_are_not_split():
    parsed, errors = _rows([("Tir contre-attaque", "but"), ("Tir contré", ""), ("Shot blocked", "")])
    assert not errors and parsed == [('tir', 'but', 'contre_attaque'), ('tir', 'contre', 'jeu_place'),
                                     ('tir', 'contre', 'jeu_place')]


def test_json_export_uses_the_same_reading():
    data = json.dumps([{"period": 1, "clock": "6:00", "team": "A", "cap": 4, "type": "Shot - Goal"}])
    _, parsed, errors, _ = merge_csv_files([("x.json", data)])
    assert not errors and [(e['type'], e['issue']) for e in parsed] == [('tir', 'but')]
