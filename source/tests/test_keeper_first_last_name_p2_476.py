"""P2-476 : « Prénom gardienne » + « Nom gardienne » séparés : avant, seul le nom de famille de la gardienne était lu
(« Prénom gardienne » listée non lue) — deux gardiennes de même nom confondues. Réunies comme pour la tireuse (P2-472)."""
from analytics.app_bridge import merge_csv_files

HEAD = "Periode,Chrono,Equipe,Bonnet,Type,Issue,Gardienne,{first},{last}\n"
ROWS = "1,07:00,A,4,tir,arret,1,Julie,Martin\n1,06:00,B,7,tir,but,13,Lea,Petit\n"


def _merge(first, last):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("m.csv", HEAD.format(first=first, last=last) + ROWS)], conflicts=conflicts)
    assert not errors, errors
    return parsed, conflicts


def test_keeper_first_and_last_name_columns_are_joined():
    for first, last in (("Prénom gardienne", "Nom gardienne"), ("Goalkeeper first name", "Goalkeeper name"),
                        ("Vorname Torwart", "Nom de la gardienne")):
        parsed, conflicts = _merge(first, last)
        assert [(e['gardienne'], e['nom_gardienne']) for e in parsed] == [('1', 'Julie Martin'), ('13', 'Lea Petit')], first
        assert not any("non lues" in c and first in c for c in conflicts), conflicts


def test_without_keeper_last_name_column_first_name_is_not_guessed():
    conflicts = []
    csv = "Periode,Chrono,Equipe,Bonnet,Type,Issue,Gardienne,Prénom gardienne\n1,07:00,A,4,tir,arret,1,Julie\n"
    _, parsed, errors, _ = merge_csv_files([("m.csv", csv)], conflicts=conflicts)
    assert not errors and parsed[0]['nom_gardienne'] == ''
    assert any("non lues" in c and "Prénom gardienne" in c for c in conflicts), conflicts
