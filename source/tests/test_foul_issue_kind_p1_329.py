"""P1-329 : une ligne « faute » dont la colonne issue donne la nature de la faute (« exclusion », « penalty »…) était
comptée comme faute ORDINAIRE (exclusion commise perdue : infériorité, exclusions, contrôles). Une issue inconnue était
acceptée en silence ; elle est maintenant rejetée avec la raison."""
from analytics.app_bridge import merge_csv_files
from analytics.events import compute, load_events


def _rows(issue):
    text = f"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,faute,{issue}\n1,6:40,B,5,tir,but\n"
    merged, _, errors, _ = merge_csv_files([("m.csv", text)], conflicts=[])
    events, _ = load_events(merged)
    return [(e["type"], e["equipe"], e["joueur"], e.get("joueur2", ""), e.get("issue", ""))
            for e in events if e["type"] != "tir"], errors


def test_foul_issue_gives_the_foul_kind():
    assert _rows("exclusion")[0] == [("exclusion", "A", "4", "", "")]
    assert _rows("Exclusion 20s")[0] == [("exclusion", "A", "4", "", "")]
    assert _rows("major")[0] == [("exclusion", "A", "4", "", "")]
    assert _rows("penalty")[0] == [("penalty_concede", "A", "4", "", "")]
    assert _rows("ordinaire")[0] == [("faute", "A", "4", "", "")]
    assert _rows("minor")[0] == [("faute", "A", "4", "", "")]
    # obtenue : faute de l'AUTRE équipe, joueuse de la ligne en provocatrice (règle P1-139 conservée)
    assert _rows("exclusion_obtenue")[0] == [("exclusion", "B", "", "4", "")]
    assert _rows("obtenue")[0] == [("faute", "B", "", "4", "")]


def test_unknown_foul_issue_is_rejected_not_counted():
    rows, errors = _rows("blabla")
    assert rows == []
    assert errors and "nature de la faute inconnue" in errors[0]


def test_exclusion_coded_as_foul_counts_in_team_stats():
    text = ("periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,faute,exclusion\n1,6:50,B,5,tir,but,\n"
            "1,6:00,A,6,tir,arret\n")
    merged, _, errors, _ = merge_csv_files([("m.csv", text)], conflicts=[])
    events, _ = load_events(merged)
    stats = compute(events)
    team = stats["equipes"]["A"]
    assert team["exclusions_commises"] == 1
