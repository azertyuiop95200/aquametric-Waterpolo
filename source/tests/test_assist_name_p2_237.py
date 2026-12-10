"""P2-237 : nom de la passeuse décisive (« Assist name » « 4 Durand », colonne passeuse « Durand (4) ») : avant, bonnet
seul gardé, nom perdu (rapport, tableur, effectif lu). Rattaché à l'équipe de la tireuse ; sur une autre action
(exclusion : joueur2 de l'équipe adverse ?) jamais attribué."""
from analytics.app_bridge import merge_csv_files
from analytics.events import compute, load_events
from analytics.stats_export import players_csv


def _names(text):
    merged, _, errors, _ = merge_csv_files([("x.csv", text)], conflicts=[])
    assert not errors, errors
    events, _ = load_events(merged)
    return events, compute(events)


def test_assist_name_column_and_cap_name_cell():
    events, S = _names("Period,Clock,Team,Cap,Event,Result,Assist name\n1,7:00,A,7,Shot,Goal,4 Durand\n")
    assert events[0]["joueur2"] == "4" and S["noms_joueuses"][("A", "4")] == "Durand"
    events, S = _names("periode,chrono,equipe,bonnet,type,issue,passeuse\n1,7:00,A,7,tir,but,Durand (4)\n"
                       "1,6:00,B,3,tir,but,\n")
    assert S["noms_joueuses"] == {("A", "4"): "Durand"}
    assert "Durand" in players_csv(S)


def test_exclusion_second_player_name_never_attributed():
    _, S = _names("periode,chrono,equipe,joueur,type,joueur2\n1,7:00,A,7,exclusion,3 Roux\n")
    assert S["noms_joueuses"] == {}
