"""P1-229 : ligne CSV avec plus de valeurs que d'en-têtes (séparateur non protégé) -> colonnes décalées, ligne rejetée."""
from analytics.app_bridge import merge_csv_files

HEAD = "periode,chrono,equipe,joueur,type,issue\n"


def test_shifted_row_is_rejected_and_listed():
    text = HEAD + "1,07:00,A,4,tir,but\n1,06:00,B,Dupont, M.,tir,arret\n"
    _, parsed, errors, _ = merge_csv_files([("match.csv", text.encode())])
    assert len(parsed) == 1 and parsed[0]["equipe"] == "A"
    assert any("de plus que d'en-têtes" in e and "arret" in e for e in errors), errors


def test_trailing_empty_values_do_not_reject():
    text = HEAD + "1,07:00,A,4,tir,but,,\n"
    _, parsed, errors, _ = merge_csv_files([("match.csv", text.encode())])
    assert errors == [] and len(parsed) == 1


def test_quoted_separator_is_fine():
    text = HEAD + '1,06:00,B,"Dupont, M.",tir,arret\n'
    _, parsed, errors, _ = merge_csv_files([("match.csv", text.encode())])
    assert len(parsed) == 1 or errors  # joueur non numérique : géré par la validation habituelle
    assert not any("de plus que d'en-têtes" in e for e in errors)


def test_comma_in_last_note_column_is_kept_not_rejected():
    text = "periode,chrono,equipe,joueur,type,issue,note\n1,07:00,A,4,tir,but,lob, en extension\n"
    _, parsed, errors, _ = merge_csv_files([("match.csv", text.encode())])
    assert errors == [] and len(parsed) == 1
    assert parsed[0]["note"] == "lob, en extension"


def test_shift_into_last_stat_column_rejected_even_if_row_looks_valid():
    # « situation » en dernier : « Martin, L. » décale tout -> type « L. »… ; ici décalage qui reste plausible :
    text = "periode,chrono,equipe,type,issue,situation\n1,06:00,B,tir,but,jeu_place,superiorite\n"
    _, parsed, errors, _ = merge_csv_files([("match.csv", text.encode())])
    assert parsed == [] and any("de plus que d'en-têtes" in e for e in errors)
