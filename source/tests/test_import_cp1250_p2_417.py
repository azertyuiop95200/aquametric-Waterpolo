"""P2-417 : CSV d'Excel en croate / serbe / hongrois / polonais (Windows-1250).

Avant : lu en Windows-1252, « Momčad » / « Igrač » / « Četvrtina » devenaient « Momèad » / « Igraè » / « Èetvrtina »
(colonnes obligatoires « absentes » : fichier entier refusé) et « Đorđević » « Ðorðeviæ »."""
import pytest

from analytics.app_bridge import _decode, merge_csv_files

HR = ("Četvrtina;Preostalo vrijeme;Momčad;Igrač;Akcija;Ishod\n"
      "1;7:30;A;7 Đorđević;Udarac;Gol\n1;6:10;B;3 Šarić;Isključenje;\n2;5:00;A;5 Čolić;Udarac;Gol\n")


def test_croatian_cp1250_csv_is_imported():
    _, parsed, errors, _ = merge_csv_files([("hr.csv", HR.encode("cp1250"))])
    assert not errors, errors
    assert [(e["equipe"], e["joueur"], e["type"]) for e in parsed] == [
        ("A", "7", "tir"), ("B", "3", "exclusion"), ("A", "5", "tir")]
    assert [e.get("nom") for e in parsed] == ["Đorđević", "Šarić", "Čolić"]


SAMPLES = [
    HR, "Momčad;Igrač;Isključenje;Čolić\n", "Igrač,Momčad\n", "Ćirić, Šarić, Žana, Vučić\n",
    "Játékos, Kiállítás, Szőke, Fűzfa, Kővári\n", "Łukasz, Wiśniewska, Gwiazda, Mąka, żona\n", "Ľubomír, Štefan\n",
    # textes d'Europe de l'Ouest : jamais pris pour du Windows-1250
    "7 Léa Hébert,tir,arrêt, à côté, très, Noël, Saint-Étienne, garçon, où, sûr\n", "Mère, père, frère\n",
    "Ève, Hélène, Thérèse\n", "ÉQUIPE A,ÉLODIE,ÇA, À CÔTÉ\n", "Straße, Größe, Müller, Torhüterin\n",
    "José, Martín, Peña, Íñigo, Ángel\n", "Città, perché, più\n", "São Paulo, Conceição, João\n",
    "Ålesund, Øyvind, Søren, Mærsk\n",
]


@pytest.mark.parametrize("text", SAMPLES)
@pytest.mark.parametrize("encoding", ["cp1252", "cp1250", "mac_roman"])
def test_8bit_encodings_are_told_apart(text, encoding):
    try:
        raw = text.encode(encoding)
    except UnicodeEncodeError:
        pytest.skip("caractères absents de cet encodage")
    assert _decode(raw) == text
