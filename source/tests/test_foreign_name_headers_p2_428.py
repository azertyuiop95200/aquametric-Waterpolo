"""P2-428 : colonne du nom de la joueuse dans les autres langues lues — perdue avant (« colonne non lue »)."""
import pytest

from analytics.app_bridge import merge_csv_files


@pytest.mark.parametrize('cap,name', [('Bonnet', 'Nombre'), ('Gorro', 'Jugador'), ('Calottina', 'Giocatrice'),
                                      ('Calotta', 'Nome'), ('#', 'Név'), ('Sapka', 'Név'), ('Broj', 'Ime'),
                                      ('Touca', 'Jogadora'), ('Cap', 'Naam'), ('Cap', 'Spieler'), ('Cap', 'Имя'),
                                      ('Cap', 'Όνομα'), ('Číslo', 'Jméno')])
def test_name_next_to_cap_kept(cap, name):
    csv, _rows, errors = merge_csv_files(
        [('x.csv', f'periode;chrono;equipe;{cap};{name};type;issue\n1;7:00;A;5;Ana Pérez;tir;but\n')],
        conflicts=[])[:3]
    assert errors == []
    row = csv.splitlines()[1].split(',')
    assert row[3] == '5' and row[13] == 'Ana Pérez', (cap, name, row)


def test_name_column_alone_identifies_the_player():
    csv, _rows, errors = merge_csv_files(
        [('x.csv', 'periode;chrono;equipe;Nombre;type;issue\n1;7:00;A;Ana Pérez;tir;but\n')], conflicts=[])[:3]
    assert errors == [] and csv.splitlines()[1].split(',')[3] == 'Ana Pérez'
