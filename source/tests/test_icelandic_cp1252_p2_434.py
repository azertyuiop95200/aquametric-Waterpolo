"""P2-434 : noms islandais en Windows-1252 (« þ ð » = octets de « ş ğ » turcs et « ţ đ » d'Europe centrale) lus juste ;
turc (Windows-1254), croate / roumain (Windows-1250) toujours détectés."""
import pytest

from analytics.app_bridge import _decode_bytes, merge_csv_files

ICELANDIC = ('periode;chrono;equipe;joueur;nom;type;issue\n'
             '1;7:32;A;5;Þórður Jónsson;tir;but\n1;6:10;B;3;Guðrún Þorsteinsdóttir;tir;arret\n'
             '2;5:00;A;7;Sigríður Ægisdóttir;exclusion;\n')


@pytest.mark.parametrize('text', [
    ICELANDIC,
    'Lið;Leikmaður;Aðgerð\nÁrmann;Þórður Jónsson;Mark\n',
    'Name\nGuðrún Jónsdóttir\n',
])
def test_icelandic_cp1252_kept(text):
    assert _decode_bytes(text.encode('cp1252')) == text


def test_icelandic_names_in_report_rows():
    csv, _rows, errors = merge_csv_files([('leikur.csv', _decode_bytes(ICELANDIC.encode('cp1252')))], conflicts=[])[:3]
    assert errors == []
    assert 'Þórður Jónsson' in csv and 'Guðrún Þorsteinsdóttir' in csv and 'Sigríður Ægisdóttir' in csv


@pytest.mark.parametrize('text, enc', [
    ('Takım;İsim\nA;Ayşe Doğan\n', 'cp1254'),
    ('Takım;İsim;Sonuç\nA;Gülşen Çağlar;Kurtarış\n', 'cp1254'),
    ('Momčad;Igrač\nA;Đorđe Đurić\n', 'cp1250'),
    ('Echipă;Nume\nA;Elena Ţurcanu\n', 'cp1250'),
    ('Csapat;Játékos\nA;Kovács Dénes\n', 'cp1250'),
])
def test_other_languages_unchanged(text, enc):
    assert _decode_bytes(text.encode(enc)) == text
