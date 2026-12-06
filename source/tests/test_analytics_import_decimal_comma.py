"""P1-148 : virgule décimale des tableurs français dans x / y / video_s."""
from analytics import app_bridge, events


FRENCH_CSV = (
    "periode;chrono;equipe;joueur;type;issue;situation;x;y;video_s\n"
    "1;7:00;A;5;tir;but;;3,5;10;12,5\n"
    "1;6:00;B;4;tir;arret;;4,2;8,5;\n"
)


def test_decimal_comma_coordinates_are_read_not_rejected():
    csv_text, rows, errors, _ = app_bridge.merge_csv_files([("feuille.csv", FRENCH_CSV.encode("utf-8"))])
    assert errors == []
    assert [(r["x"], r["y"]) for r in rows] == [(3.5, 10.0), (4.2, 8.5)]
    assert rows[0]["video_s"] == 12.5
    # CSV canonique stocké : point décimal, réimportable tel quel.
    assert ",3.5,10," in csv_text and ",4.2,8.5," in csv_text


def test_decimal_comma_shot_counts_in_zone_tables():
    csv_text, rows, errors, _ = app_bridge.merge_csv_files([("feuille.csv", FRENCH_CSV.encode("utf-8"))])
    stats = events.compute(rows)
    assert stats["equipes"]["A"]["distance_tir_moy"] is not None
    assert sum(z["tirs"] for z in stats["equipes"]["A"]["par_zone"].values()) == 1


def test_unreadable_coordinate_gives_clear_message_not_python_error():
    rows, errors = events.load_events("periode,chrono,equipe,type,issue,x,y\n1,7:00,A,tir,but,abc,3\n")
    assert rows == []
    assert errors == ["ligne 2 : x illisible « abc » (nombre attendu, ex. 3.5)"]
    assert "could not convert" not in errors[0]


def test_nan_coordinate_rejected_instead_of_poisoning_zones():
    rows, errors = events.load_events("periode,chrono,equipe,type,issue,x,y\n1,7:00,A,tir,but,nan,3\n")
    assert rows == [] and "x illisible" in errors[0]


def test_load_events_accepts_quoted_decimal_comma():
    rows, errors = events.load_events('periode,chrono,equipe,type,issue,x,y\n1,7:00,A,tir,but,"3,5","9,75"\n')
    assert errors == [] and (rows[0]["x"], rows[0]["y"]) == (3.5, 9.75)
