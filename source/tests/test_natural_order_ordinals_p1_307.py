"""P1-307 : parties vidéo nommées par des ordinaux en toutes lettres assemblées dans l'ordre du match."""
from services.natural_order import natural_key


def test_french_ordinal_words_sort_in_match_order():
    names = ["Quatrième période.mp4", "Deuxième période.mp4", "Troisième période.mp4", "Première période.mp4"]
    assert sorted(names, key=natural_key) == ["Première période.mp4", "Deuxième période.mp4",
                                              "Troisième période.mp4", "Quatrième période.mp4"]
    # sans accents, casse mélangée, « seconde mi-temps »
    assert sorted(["SECONDE mi-temps.mov", "premiere mi-temps.mov"], key=natural_key) == [
        "premiere mi-temps.mov", "SECONDE mi-temps.mov"]


def test_english_ordinal_words_sort_in_match_order():
    names = ["fourth quarter.mp4", "second quarter.mp4", "first quarter.mp4", "third quarter.mp4"]
    assert sorted(names, key=natural_key) == ["first quarter.mp4", "second quarter.mp4", "third quarter.mp4",
                                              "fourth quarter.mp4"]
    assert sorted(["Second_Half.mp4", "First_Half.mp4"], key=natural_key) == ["First_Half.mp4", "Second_Half.mp4"]


def test_ordinal_words_mix_with_numbers_and_whole_words_only():
    # un ordinal en lettres et le même rang en chiffres donnent la même clé
    assert natural_key("Première période.mp4") == natural_key("1 periode.mp4")
    # mot entier seulement : « seconds » ou « firstteam » ne sont pas des ordinaux
    assert natural_key("seconds.mp4") == [["seconds"], ".mp4"]  # P1-400 : [nom, extension]
    assert natural_key("firstteam.mp4")[0][0] == "firstteam"
    # numéros ordinaires inchangés (Q2 avant Q10)
    assert sorted(["Q10.mp4", "Q2.mp4"], key=natural_key) == ["Q2.mp4", "Q10.mp4"]


def test_period_named_by_ordinal_word_in_file_name_and_cells():
    from analytics.app_bridge import _period_label, merge_csv_files, period_from_name
    assert period_from_name("Première période.csv") == "1"
    assert period_from_name("deuxieme periode.csv") == "2"
    assert period_from_name("second quarter.csv") == "2"
    assert period_from_name("Quatrième quart-temps.csv") == "4"
    # une mi-temps n'est pas une période ; mot entier seulement
    assert period_from_name("Première mi-temps.csv") is None
    assert period_from_name("secondaire.csv") is None
    assert _period_label("Troisième période") == "3"
    assert _period_label("seconds") == "seconds"
    body = "chrono,equipe,joueur,type,issue\n05:00,A,7,tir,but\n"
    text, rows, errors, _dup = merge_csv_files([("Deuxième période.csv", body), ("Première période.csv", body)])
    assert not errors
    assert sorted(str(r["periode"]) for r in rows) == ["1", "2"]
