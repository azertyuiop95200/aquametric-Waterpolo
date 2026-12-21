"""P2-418 : CSV d'Excel en russe / serbe cyrillique (Windows-1251) ou en grec (Windows-1253).

Les en-têtes russes / serbes / grecs sont lus depuis P2-328, mais seulement en UTF-8 : lu en Windows-1252,
« Команда » devenait « Êîìàíäà » et le fichier entier était refusé (« colonnes obligatoires absentes »)."""
import pytest

from analytics.app_bridge import _decode, merge_csv_files

RU = ("Четверть;Оставшееся время;Команда;Игрок;Действие;Результат\n"
      "1;7:30;A;7 Иванова;Бросок;Гол\n1;6:10;B;3 Петрова;Удаление;\n")
SR = "Четвртина;Preostalo vrijeme;Екипа;Играч;Акција;Исход\n1;7:30;A;7 Ђорђевић;Шут;Гол\n"
GR = "Περίοδος;Ομάδα;Παίκτρια;Ενέργεια;Αποτέλεσμα\n1;A;7 Παπαδοπούλου;Σουτ;Γκολ\n"


@pytest.mark.parametrize("text, encoding", [(RU, "cp1251"), (SR, "cp1251"), (GR, "cp1253"),
                                            ("Отбор;Играч;Четвърт;Резултат\n", "cp1251")])
def test_non_latin_8bit_files_are_decoded(text, encoding):
    assert _decode(text.encode(encoding)) == text


@pytest.mark.parametrize("text, encoding, names", [(RU, "cp1251", ["Иванова", "Петрова"]),
                                                   (SR, "cp1251", ["Ђорђевић"])])
def test_cyrillic_cp1251_csv_is_imported_like_utf8(text, encoding, names):
    _, parsed, errors, _ = merge_csv_files([("x.csv", text.encode(encoding))])
    _, parsed_utf8, _, _ = merge_csv_files([("x.csv", text.encode("utf-8"))])
    assert not errors, errors
    assert [e.get("nom") for e in parsed] == names
    assert [(e["equipe"], e["type"], e["issue"]) for e in parsed] == \
        [(e["equipe"], e["type"], e["issue"]) for e in parsed_utf8]


@pytest.mark.parametrize("text", ["7 Léa Hébert,tir,arrêt, à côté, très, où\n", "Straße, Größe, Müller\n",
                                  "Ålesund, Øyvind, Søren\n", "Ève, Éloïse, À CÔTÉ, ÉTÉ\n"])
def test_western_text_is_never_taken_for_cyrillic_or_greek(text):
    assert _decode(text.encode("cp1252")) == text


@pytest.mark.parametrize("header", ["Χρόνος που απομένει", "Υπόλοιπος χρόνος"])
@pytest.mark.parametrize("encoding", ["utf-8", "cp1253"])
def test_greek_remaining_time_header_is_chrono_p2_419(header, encoding):
    text = f"Περίοδος;Ομάδα;Παίκτρια;Ενέργεια;Αποτέλεσμα;{header}\n1;A;7 Παπαδοπούλου;Σουτ;Γκολ;7:30\n"
    _, parsed, errors, _ = merge_csv_files([("gr.csv", text.encode(encoding))])
    assert not errors, errors
    assert [(e["type"], e["issue"], e.get("nom")) for e in parsed] == [("tir", "but", "Παπαδοπούλου")]


def test_greek_bare_time_header_still_refused_as_ambiguous():
    text = "Περίοδος;Ομάδα;Παίκτρια;Ενέργεια;Αποτέλεσμα;Χρόνος\n1;A;7;Σουτ;Γκολ;7:30\n"
    _, parsed, errors, _ = merge_csv_files([("gr.csv", text.encode("utf-8"))])
    assert not parsed and "chrono" in errors[0]
