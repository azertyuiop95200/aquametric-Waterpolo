"""P1-740 : interception / contre d'issue « Ratée », « Manquée », « Tentée », « Échec » : une ligne interception
(contre) compte un ballon récupéré (tir contré) RÉUSSI ; avant, la tentative ratée était comptée comme réussie, en
silence. Refusée avec la raison ; jamais inversée ni devinée. Issue vide / « Réussie » / raison (« Steal ») inchangées."""
import pytest

from analytics import app_bridge


def _merge(type_, issue):
    text = f"periode,chrono,equipe,bonnet,type,issue\n1,7:00,A,5,{type_},{issue}\n"
    out, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", text.encode())])
    return rows, errors


@pytest.mark.parametrize("type_,issue", [
    ("interception", "Ratée"), ("interception", "Manquée"), ("interception", "Tentée"), ("interception", "Échec"),
    ("interception", "Failed"), ("contre", "Raté"), ("contre", "Manqué"), ("Steal", "Missed"),
    ("Block", "Attempted"),
])
def test_failed_steal_or_block_refused_with_reason(type_, issue):
    rows, errors = _merge(type_, issue)
    assert rows == [] and len(errors) == 1 and "tentative ratée non comptée" in errors[0]


def test_goal_on_steal_line_kept_and_flagged_as_unused_issue():
    # Décision P3-451 : « but » sur une interception = colonne peut-être décalée, gardée et signalée (pas refusée).
    rows, errors = _merge("interception", "But")
    assert errors == [] and rows[0]["type"] == "interception"


@pytest.mark.parametrize("type_,issue", [
    ("interception", ""), ("interception", "Réussie"), ("interception", "Steal"), ("contre", ""), ("contre", "Réussi"),
])
def test_successful_steal_or_block_still_counted(type_, issue):
    rows, errors = _merge(type_, issue)
    assert errors == [] and rows[0]["type"] == type_
