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


# P1-149 : période « 1.0 » (export pandas / LibreOffice) lue, messages clairs sinon.
def test_period_written_as_float_is_read():
    text = "periode;chrono;equipe;type;issue\n1.0;7:00;A;tir;but\n2,0;6:00;B;tir;but\n1.5;5:00;A;tir;but\n"
    csv_text, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", text.encode())])
    assert [(r["periode"], r["equipe"]) for r in rows] == [(1, "A"), (2, "B")]
    assert len(errors) == 1 and "periode illisible « 1.5 »" in errors[0]   # jamais arrondi


def test_missing_or_unreadable_period_messages_are_clear():
    _, _, errors, _ = app_bridge.merge_csv_files(
        [("f.csv", b"periode,chrono,equipe,type,issue\n,7:00,A,tir,but\nQ,7:00,A,tir,but\n")])
    assert errors[0] == "f.csv, ligne 2 : periode manquante"
    assert errors[1].startswith("f.csv, ligne 3 : periode illisible « Q »")
    assert not any("invalid literal" in e for e in errors)


def test_missing_column_message_names_the_column():
    rows, errors = events.load_events("chrono,equipe,type\n7:00,A,tir\n")
    assert errors == ["ligne 2 : colonne « periode » absente"]


# P1-150 : dixièmes du tableau avec virgule décimale.
def test_clock_tenths_with_decimal_comma():
    assert events.parse_clock("0:05,3") == 5.3
    _, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", "periode;chrono;equipe;type;issue\n1;0:05,3;A;tir;but\n".encode())])
    assert errors == [] and rows[0]["chrono"] == 5.3


def test_clock_without_colon_and_comma_stays_flagged_ambiguous():
    # « 7,30 » : m.ss ou minutes décimales ? Jamais deviné (P2-47).
    _, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", "periode;chrono;equipe;type;issue\n1;7,30;A;tir;but\n".encode())])
    assert rows == [] and "ambigu" in errors[0]


# P1-151 : bonnets exportés en nombres décimaux (« 7.0 ») = même joueuse que « 7 ».
def test_caps_written_as_floats_merge_with_integer_caps():
    text = "periode;chrono;equipe;joueur;type;issue;joueur2;gardienne\n1;7:00;A;7.0;tir;but;3,0;1.0\n1;6:00;A;7;tir;but;3;1\n"
    _, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", text.encode())])
    assert errors == []
    assert {(r["joueur"], r["joueur2"], r["gardienne"]) for r in rows} == {("7", "3", "1")}
    stats = events.compute(rows)
    assert stats["joueuses"][("A", "7")]["buts"] == 2


def test_cap_with_real_decimal_is_not_rounded():
    assert app_bridge._cap_label("7.5") == "7.5"


# P1-152 : unité écrite dans la case (mètres pour x / y, secondes pour video_s).
def test_unit_written_in_coordinate_and_video_cells_is_read():
    text = "periode;chrono;equipe;type;issue;x;y;video_s\n1;7:00;A;tir;but;3,5 m;10m;95 s\n1;6:00;B;tir;arret;4.2 M;8,5 m.;12,5s\n"
    csv_text, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", text.encode())])
    assert errors == []
    assert [(r["x"], r["y"], r["video_s"]) for r in rows] == [(3.5, 10.0, 95.0), (4.2, 8.5, 12.5)]
    assert " m" not in csv_text and "95 s" not in csv_text   # CSV stocké canonique


def test_other_units_are_never_converted_silently():
    for cell in ("350 cm", "3.5 ft"):
        rows, errors = events.load_events(f"periode,chrono,equipe,type,issue,x,y\n1,7:00,A,tir,but,{cell},3\n")
        assert rows == [] and "x illisible" in errors[0]
    rows, errors = events.load_events("periode,chrono,equipe,type,issue,video_s\n1,7:00,A,tir,but,2 min\n")
    assert rows == [] and "video_s illisible" in errors[0]
    rows, errors = events.load_events("periode,chrono,equipe,type,issue,x,y\n1,7:00,A,tir,but,m,3\n")
    assert rows == [] and "x illisible" in errors[0]   # lettre seule : pas un nombre
