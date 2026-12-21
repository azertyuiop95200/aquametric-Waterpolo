"""P2-431 / P2-432 / P2-433 : exports polonais et turcs (fichier entier refusé avant), turc en Windows-1254 et roumain en
Windows-1250 détectés (noms abîmés, en-têtes non lus avant)."""
import pytest

from analytics.app_bridge import _decode_bytes, merge_csv_files

EXPECTED = [['1', '7:32', 'A', '5', 'tir', 'but', 'superiorite'], ['1', '6:10', 'B', '3', 'tir', 'arret', ''],
            ['2', '5:00', 'A', '7', 'exclusion', '', ''], ['2', '4:00', 'B', '9', 'tir', 'hors_cadre', 'contre_attaque'],
            ['3', '3:00', 'A', '4', 'perte', '', ''], ['3', '2:00', 'B', '2', 'tir', 'poteau', 'inferiorite']]
POLISH = ('Kwarta;Pozostały czas;Drużyna;Czepek;Imię i nazwisko;Akcja;Wynik;Sytuacja\n'
          '1;7:32;A;5;Łucja Wąsowska;Rzut;Bramka;Przewaga\n1;6:10;B;3;Zofia Ślęzak;Rzut;Obroniony;\n'
          '2;5:00;A;7;Agnieszka Żółć;Wykluczenie;;\n2;4:00;B;9;Małgorzata Kaźmierczak;Rzut;Niecelny;Kontratak\n'
          '3;3:00;A;4;Joanna Nowak;Strata piłki;;\n3;2:00;B;2;Ewa Dąbrowska;Rzut;Słupek;Osłabienie\n')
TURKISH = ('Periyot;Kalan süre;Takım;Bone;İsim;Aksiyon;Sonuç;Durum\n'
           '1;7:32;A;5;Ayşe Yılmaz;Şut;Gol;Sayısal üstünlük\n1;6:10;B;3;Elif Doğan;Şut;Kurtarış;\n'
           '2;5:00;A;7;Gülşen Çağlar;İhraç;;\n2;4:00;B;9;Zeynep Işık;Atış;Dışarı;Kontra atak\n'
           '3;3:00;A;4;Selin Öztürk;Top kaybı;;\n3;2:00;B;2;Merve Şahin;Şut;Direk;Sayısal eksiklik\n')
ROMANIAN = ('Sfert;Timp rămas;Echipă;Cască;Nume;Acţiune;Rezultat;Situaţie\n'
            '1;7:32;A;5;Ana Ştefănescu;Aruncare;Gol;Superioritate\n1;6:10;B;3;Ioana Mureşan;Aruncare;Apărat;\n'
            '2;5:00;A;7;Maria Pop;Eliminare;;\n2;4:00;B;9;Elena Ţurcanu;Aruncare;Pe lângă;Contraatac\n'
            '3;3:00;A;4;Irina Stan;Minge pierdută;;\n3;2:00;B;2;Dana Bălan;Aruncare;Bară;Inferioritate\n')


def _rows(text):
    csv, _rows, errors = merge_csv_files([('mecz.csv', text)], conflicts=[])[:3]
    return [line.split(',') for line in csv.splitlines()[1:]], errors


@pytest.mark.parametrize('text, enc', [(POLISH, 'utf-8'), (POLISH, 'cp1250'), (TURKISH, 'utf-8'), (TURKISH, 'cp1254'),
                                       (ROMANIAN, 'utf-8'), (ROMANIAN, 'cp1250')])
def test_export_read_with_names(text, enc):
    decoded = _decode_bytes(text.encode(enc))
    assert decoded == text
    rows, errors = _rows(decoded)
    assert errors == []
    assert [r[:7] for r in rows] == EXPECTED
    assert [r[13] for r in rows] == [line.split(';')[4] for line in text.splitlines()[1:]]


@pytest.mark.parametrize('header', ['Czas', 'Süre'])
def test_ambiguous_time_columns_refused(header):
    rows, errors = _rows(f'Kwarta;{header};Drużyna;Czepek;Akcja;Wynik\n1;7:00;A;5;Rzut;Bramka\n')
    assert rows == [] and 'ne dit pas lequel' in str(errors)


@pytest.mark.parametrize('text', ['Nº;Nome;Ação;Situação\n5;São;não\n', 'nº 5;1º;2ª;Conceição\n',
                                  'Léa Hébert;arrêt;à côté;Novotný\n', 'Đorđević;Igrač;Momčad\n'])
def test_other_encodings_unchanged(text):
    enc = 'cp1250' if 'đ' in text else 'cp1252'
    assert _decode_bytes(text.encode(enc)) == text
