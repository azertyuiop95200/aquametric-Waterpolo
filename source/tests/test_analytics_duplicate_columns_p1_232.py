"""P1-232 : même colonne sous deux graphies.
- CSV « joueur,Joueur » : la dernière écrasait la première, même vide (bonnet perdu sans le dire) ;
- JSON « Player » dans un objet, « player » dans un autre : la 2e graphie était non lue (joueuse perdue)."""
import json

from analytics.app_bridge import merge_csv_files


def test_csv_duplicate_column_first_non_empty_kept_contradiction_rejected():
    text = (b"periode,chrono,equipe,type,issue,joueur,Joueur\n1,5:00,A,tir,but,7,\n1,4:00,A,tir,but,,8\n"
            b"1,3:00,A,tir,but,7,9\n1,2:00,A,tir,but,6,6\n")
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)])
    assert [r["joueur"] for r in parsed] == ["7", "8", "6"]
    assert len(errors) == 1 and "ligne 4" in errors[0] and "contradictoires" in errors[0]


def test_json_key_spellings_unified_across_objects():
    doc = [{"period": 1, "clock": "5:00", "team": "A", "type": "shot", "result": "goal", "Player": 7, "Assist": 3},
           {"Period": 1, "Clock": "4:00", "Team": "B", "Type": "shot", "Result": "saved", "player": 5, "assist": 2}]
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("m.json", json.dumps(doc).encode())], conflicts=conflicts)
    assert errors == [] and not any("non lues" in c for c in conflicts)
    assert [(r["joueur"], r["joueur2"]) for r in parsed] == [("7", "3"), ("5", "2")]


def test_json_two_spellings_in_one_object_with_different_values_rejected():
    doc = [{"period": 1, "clock": "3:00", "team": "A", "type": "shot", "result": "goal", "Player": 7, "player": 8}]
    _, parsed, errors, _ = merge_csv_files([("m.json", json.dumps(doc).encode())])
    assert parsed == [] and "plusieurs valeurs" in errors[0]
    assert "aucune action lisible" in errors[-1]  # motif gardé même si le fichier entier est refusé
