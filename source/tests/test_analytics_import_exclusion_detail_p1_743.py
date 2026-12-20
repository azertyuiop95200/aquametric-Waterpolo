"""P1-743 : issue / type d'EXCLUSION qui en précise la nature.
- « Définitive », « Sans remplacement », type « Exclusion définitive » : exclusion pour le reste du match (note lue par le
  temps de jeu, le +/- et les contrôles) ; avant, issue inutilisée / simple exclusion (joueuse encore « en jeu »).
- « Avec remplacement » : exclusion avec remplacement (EWS), comme le type.
- « Avec penalty », « + penalty », type « Exclusion + penalty » : exclusion ET penalty concédé ; avant, penalty perdu.
- « Penalty » / « 5m » seuls : exclusion et penalty, ou penalty à la place ? refus expliqué (avant : exclusion seule)."""
import pytest

from analytics.app_bridge import merge_csv_files, rows_to_csv
from analytics.events import compute, load_events


def _merge(typ, issue):
    text = f"periode,chrono,equipe,bonnet,type,issue\n1,7:00,A,5,{typ},{issue}\n"
    _, rows, errors, _ = merge_csv_files([("f.csv", text.encode())])
    return rows, errors


@pytest.mark.parametrize("typ,issue", [("exclusion", "Définitive"), ("exclusion", "Exclusion définitive"),
                                       ("exclusion", "Sans remplacement"), ("Exclusion définitive", ""),
                                       ("Exclusion définitive", "Définitive")])
def test_definitive_exclusion_noted(typ, issue):
    rows, errors = _merge(typ, issue)
    assert errors == [] and [(r["type"], r["equipe"], r["issue"]) for r in rows] == [("exclusion", "A", "")]
    assert rows[0]["note"].startswith("exclusion définitive")


def test_ews_issue_noted_like_the_type():
    rows, errors = _merge("exclusion", "Avec remplacement")
    assert errors == [] and rows[0]["note"].startswith("exclusion avec remplacement") and rows[0]["issue"] == ""


def test_offensive_issue_noted():
    rows, errors = _merge("exclusion", "Offensive")
    assert errors == [] and rows[0]["note"] == "exclusion offensive" and rows[0]["equipe"] == "A"


@pytest.mark.parametrize("typ,issue", [("exclusion", "Avec penalty"), ("exclusion", "+ penalty"),
                                       ("exclusion", "Et penalty"), ("Exclusion + penalty", ""),
                                       ("Exclusion et penalty", ""), ("Exclusion avec penalty", "")])
def test_exclusion_plus_penalty_counts_both(typ, issue):
    rows, errors = _merge(typ, issue)
    assert errors == []
    assert sorted((r["type"], r["equipe"], r["joueur"]) for r in rows) == [("exclusion", "A", "5"),
                                                                          ("penalty_concede", "A", "5")]


def test_exclusion_plus_penalty_drawn_goes_to_other_team():
    rows, errors = _merge("Exclusion + penalty", "Obtenue")
    assert errors == [] and sorted((r["type"], r["equipe"], r["joueur2"]) for r in rows) == [
        ("exclusion", "B", "5"), ("penalty_concede", "B", "5")]


@pytest.mark.parametrize("issue", ["Penalty", "Pénalty", "5m", "Penalty concédé"])
def test_penalty_alone_on_exclusion_refused(issue):
    rows, errors = _merge("exclusion", issue)
    assert rows == [] and "penalty concédé à la place" in errors[0]


@pytest.mark.parametrize("issue,team", [("", "A"), ("Obtenue", "B"), ("20 s", "A"), ("Brutalité", "A")])
def test_other_exclusions_unchanged(issue, team):
    rows, errors = _merge("exclusion", issue)
    assert errors == [] and rows[0]["type"] == "exclusion" and rows[0]["equipe"] == team
    assert not rows[0]["note"].startswith("exclusion définitive")


def test_definitive_issue_stops_playing_time():
    _, rows, errors, _ = merge_csv_files([("m.csv", (
        "periode,chrono,equipe,joueur,type,issue\n1,8:00,A,5,entree,\n1,8:00,A,6,entree,\n1,2:00,A,5,exclusion,Définitive\n"
        "2,5:00,B,9,tir,but\n").encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    assert not errors
    P = compute(events)['joueuses']
    assert P[('A', '5')]['minutes'] == pytest.approx(6.0) and P[('A', '5')]['plus_moins'] == 0
    assert P[('A', '6')]['plus_moins'] == -1


def test_actions_after_definitive_exclusion_flagged():
    from analytics.consistency import checks
    _, rows, errors, _ = merge_csv_files([("m.csv", (
        "periode,chrono,equipe,joueur,type,issue\n1,6:00,A,5,Exclusion définitive,\n2,5:00,A,5,tir,but\n").encode())])
    assert not errors
    events, errors = load_events(rows_to_csv(rows))
    flagged = [m for m in checks(events, names={'A': 'Nice', 'B': 'Lille'}) if 'reste du match' in m]
    assert len(flagged) == 1 and 'exclusion définitive' in flagged[0]


@pytest.mark.parametrize("issue", ["Exclusion + penalty", "Exclusion et penalty"])
def test_foul_with_exclusion_plus_penalty_issue_counts_both(issue):
    rows, errors = _merge("faute", issue)
    assert errors == [] and sorted(r["type"] for r in rows) == ["exclusion", "penalty_concede"]


def test_foul_with_definitive_exclusion_issue_noted():
    rows, errors = _merge("faute", "Exclusion définitive")
    assert errors == [] and rows[0]["type"] == "exclusion" and rows[0]["note"].startswith("exclusion définitive")
