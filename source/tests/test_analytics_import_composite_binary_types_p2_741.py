"""P2-741 : action ET issue dans la case type (« Passe réussie », « Duel gagné », « Relance manquée », « Contre réussi ») :
avant « type inconnu ». Tentative d'interception / de contre (« Interception ratée », « Contre raté ») refusée avec la
raison (P1-740 : jamais comptée réussie). Contradiction avec la colonne issue listée, rien n'est tranché."""
import pytest

from analytics import app_bridge


def _merge(type_, issue=""):
    text = f"periode,chrono,equipe,bonnet,type,issue\n1,7:00,A,5,{type_},{issue}\n"
    out, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", text.encode())])
    return rows, errors


@pytest.mark.parametrize("type_,expected", [
    ("Passe réussie", ("passe", "reussie")), ("Bonne passe", ("passe", "reussie")), ("Duel gagné", ("duel", "gagne")),
    ("Duel - Remporté", ("duel", "gagne")), ("Duel perdu", ("duel", "perdu")), ("Relance réussie", ("relance", "reussie")),
    ("Relance manquée", ("relance", "ratee")), ("Relance ratée", ("relance", "ratee")), ("Contre réussi", ("contre", "")),
    ("Interception réussie", ("interception", "")),
])
def test_composite_binary_type_read(type_, expected):
    rows, errors = _merge(type_)
    assert errors == [] and (rows[0]["type"], rows[0]["issue"]) == expected


@pytest.mark.parametrize("type_", ["Interception ratée", "Interception - Ratée", "Contre raté", "Bloc raté",
                                   "Tentative d'interception", "Interception manquée"])
def test_failed_steal_or_block_type_refused_with_reason(type_):
    rows, errors = _merge(type_)
    assert rows == [] and "non comptée" in errors[0] and "inconnu" not in errors[0]


def test_contradiction_with_issue_column_listed():
    rows, errors = _merge("Passe réussie", "Ratée")
    assert rows == [] and "contredit la colonne issue" in errors[0]


def test_failed_pass_type_still_a_turnover():
    rows, errors = _merge("Passe ratée")
    assert errors == [] and rows[0]["type"] == "perte"
