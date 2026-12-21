"""P3-69 : la colonne « Shot type » (technique, gardée dans la note du tir depuis P2-191) était encore annoncée
« colonne non lue — la renommer » à l'import : message faux. Une vraie colonne non lue reste listée."""
from analytics.app_bridge import merge_csv_files
from analytics.events import load_events


def test_shot_type_column_kept_in_note_and_not_listed_unread():
    conflicts = []
    merged, _, errors, _ = merge_csv_files([("x.csv", "Period,Clock,Team,Cap,Event,Result,Shot type,Arbitre\n"
                                                      "1,7:00,A,7,Shot,Goal,Backhand,Dupont\n")], conflicts=conflicts)
    assert not errors
    assert "Backhand" in load_events(merged)[0][0]["note"]
    unread = [c for c in conflicts if c.startswith("colonnes non lues")]
    assert unread and "Arbitre" in unread[0] and "Shot type" not in unread[0]
