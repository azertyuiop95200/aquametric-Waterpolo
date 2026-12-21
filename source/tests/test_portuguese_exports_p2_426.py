"""P2-426 : exports portugais (Brésil, Portugal) — fichier entier refusé avant ; équivalences sans ambiguïté seulement."""
from analytics.app_bridge import HEADER_SYNONYMS, ISSUE_SYNONYMS, TYPE_SYNONYMS, merge_csv_files


def _rows(text, name='export.csv'):
    csv, _rows, errors, _dup = merge_csv_files([(name, text)], conflicts=[])[:4]
    return [line.split(',') for line in csv.splitlines()[1:]], errors


def test_portugal_export_read():
    rows, errors = _rows('Quarto;Tempo restante;Equipa;Jogador;Ação;Resultado;Situação\n'
                         '1;7:32;A;5;Remate;Golo;Superioridade\n1;6:10;B;3;Remate;Defesa;\n2;5:00;A;7;Exclusão;;\n'
                         '2;4:00;B;9;Remate;Fora;\n3;3:00;A;4;Remate;Trave;Contra-ataque\n3;2:00;B;2;Perda de bola;;\n'
                         '4;0:30;B;8;Penalidade;Golo;\n')
    assert errors == []
    assert [r[:7] for r in rows] == [
        ['1', '7:32', 'A', '5', 'tir', 'but', 'superiorite'], ['1', '6:10', 'B', '3', 'tir', 'arret', ''],
        ['2', '5:00', 'A', '7', 'exclusion', '', ''], ['2', '4:00', 'B', '9', 'tir', 'hors_cadre', ''],
        ['3', '3:00', 'A', '4', 'tir', 'poteau', 'contre_attaque'], ['3', '2:00', 'B', '2', 'perte', '', ''],
        ['4', '0:30', 'B', '8', 'tir', 'but', 'penalty']]


def test_brazil_export_with_cap_column():
    rows, errors = _rows('Período;Tempo restante;Equipe;Touca;Lance;Resultado;Goleiro\n'
                         '1;7:00;A;5;Chute;Gol;1\n1;6:00;B;4;Arremesso;Defendido;13\n')
    assert errors == []
    assert [r[:6] for r in rows] == [['1', '7:00', 'A', '5', 'tir', 'but'], ['1', '6:00', 'B', '4', 'tir', 'arret']]
    assert rows[1][12] == '13'  # gardienne


def test_exclusion_drawn_is_charged_to_the_other_team():
    rows, errors = _rows('periode;chrono;equipe;joueur;type;issue\n4;1:00;A;6;Exclusão provocada;\n')
    assert errors == [] and rows[0][2] == 'B' and rows[0][4] == 'exclusion' and rows[0][9] == '6'


def test_ambiguous_portuguese_words_not_read():
    # « Time » = équipe au Brésil mais « temps » en anglais : jamais lu comme équipe
    assert HEADER_SYNONYMS.get('time') != 'equipe'
    assert 'exclusao_sofrida' not in TYPE_SYNONYMS


def test_no_existing_entry_overridden():
    assert HEADER_SYNONYMS['periodo'] == 'periode' and HEADER_SYNONYMS['resultado'] == 'issue'
    assert ISSUE_SYNONYMS['gol'] == 'but' and ISSUE_SYNONYMS['bloqueado'] == 'contre' and TYPE_SYNONYMS['pase'] == 'passe'
