"""P1-736 / P2-737 : issues de perte au sens inversable (« Turnover won », perte « provoquée » / « obtenue » / « forcée »)
refusées avec la raison (avant : comptées en silence comme pertes de l'équipe de la ligne) ; issues de passe / relance /
duel / possession écrites autrement (féminin, synonymes sûrs) lues ; « possession ratée » refusée avec la raison."""
import pytest

from analytics import app_bridge


def _merge(type_, issue):
    text = f"periode,chrono,equipe,bonnet,type,issue\n1,7:00,A,5,{type_},{issue}\n"
    out, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", text.encode())])
    return [r.split(",") for r in out.splitlines()[1:]], errors


@pytest.mark.parametrize("type_,issue", [
    ("perte", "Won"), ("perte", "Gagnée"), ("perte", "Provoquée"), ("perte", "Obtenue"), ("perte", "Forcée"),
    ("perte", "Récupérée"), ("Turnover won", ""), ("Turnover drawn", ""), ("Turnover forced", ""),
    ("Perte provoquée", ""), ("Balle perdue", "Provoquée"),
])
def test_turnover_with_reversible_direction_is_refused_with_reason(type_, issue):
    rows, errors = _merge(type_, issue)
    assert rows == []
    assert len(errors) == 1 and "récupéré par elle ?" in errors[0] and "interception" in errors[0]


@pytest.mark.parametrize("type_,issue,expected", [
    ("perte", "Subie", "subie"), ("perte", "Steal", "steal"), ("perte", "30 s", "fin_30s"), ("perte", "", ""),
    ("Turnover", "", ""),
])
def test_turnover_of_the_line_team_still_read(type_, issue, expected):
    rows, errors = _merge(type_, issue)
    assert errors == [] and rows[0][2] == "A" and rows[0][4] == "perte" and rows[0][5] == expected


@pytest.mark.parametrize("type_,issue,expected", [
    ("passe", "Manquée", "ratee"), ("passe", "Loupée", "ratee"), ("passe", "Perdue", "ratee"),
    ("passe", "Interceptée", "ratee"), ("passe", "Mauvaise", "ratee"), ("passe", "Non réussie", "ratee"),
    ("passe", "Échec", "ratee"), ("passe", "Contrée", "ratee"),
    ("passe", "Bonne", "reussie"), ("passe", "Validée", "reussie"), ("passe", "Réussite", "reussie"),
    ("relance", "Manquée", "ratee"), ("relance", "Bonne", "reussie"),
    ("duel", "Remporté", "gagne"), ("duel", "Remportée", "gagne"), ("duel", "Perdue", "perdu"),
    ("possession", "Perdue", "perte"), ("possession", "Lost", "perte"),
])
def test_binary_issue_variants_read(type_, issue, expected):
    rows, errors = _merge(type_, issue)
    assert errors == [] and rows[0][4] == type_ and rows[0][5] == expected


@pytest.mark.parametrize("issue", ["Ratée", "Raté", "Manquée"])
def test_failed_possession_refused_with_reason(issue):
    rows, errors = _merge("possession", issue)
    assert rows == [] and "perte de balle ou tir raté ?" in errors[0]


@pytest.mark.parametrize("type_", ["Passe manquée", "Passe perdue", "Passe interceptée", "Passes perdues"])
def test_failed_pass_written_as_type_is_a_turnover(type_):
    rows, errors = _merge(type_, "")
    assert errors == [] and rows[0][4] == "perte"


def test_shot_issues_unchanged():
    rows, errors = _merge("tir", "Ratée")
    assert rows == [] and "« rate » ambiguë" in errors[0]
    rows, errors = _merge("passe", "Inconnue")
    assert rows == [] and "issue de passe" in errors[0]


@pytest.mark.parametrize("type_,issue", [("passe", "Raté"), ("passe", "Manqué"), ("relance", "Raté"), ("passe", "Perdu")])
def test_masculine_participle_on_a_pass_stays_refused(type_, issue):
    # Décision de test_analytics_merge_conflicts (« pass, raté » refusé) : accord d'un tir, jamais deviné.
    rows, errors = _merge(type_, issue)
    assert rows == [] and f"issue de {type_}" in errors[0]
