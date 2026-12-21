"""P2-367 : colonne équipe vide et nom d'équipe du match écrit dans la case de type (« Lille Goal », « Shot - Nice ») : lu
comme les boutons de timeline (P2-135), seulement si la lecture est unique. Équipe déjà en colonne, « A Goal », deux noms
d'équipe : rien n'est réécrit (refus listé)."""
from analytics.app_bridge import merge_csv_files, team_aliases

ALIASES = team_aliases('Lille', 'Nice')


def _rows(cells):
    text = "Period,Clock,Team,Cap,Event,Result\n" + "".join(
        f"1,{7 - i}:00,{team},4,{t},{r}\n" for i, (team, t, r) in enumerate(cells))
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)], aliases=ALIASES)
    return [(e['equipe'], e['type'], e['issue']) for e in parsed], errors


def test_team_name_in_the_type_cell_is_read_when_the_team_cell_is_empty():
    parsed, errors = _rows([("", "Lille Goal", ""), ("", "Shot - Nice", "Saved"), ("", "Lille Shot - Goal", ""),
                            ("", "Nice: Turnover", ""), ("", "Lille Exclusion", "")])
    assert not errors, errors
    assert parsed == [('A', 'tir', 'but'), ('B', 'tir', 'arret'), ('A', 'tir', 'but'), ('B', 'perte', ''),
                      ('A', 'exclusion', '')]


def test_ambiguous_or_contradictory_team_words_are_never_guessed():
    parsed, errors = _rows([("B", "Lille Goal", ""), ("", "A Goal", ""), ("", "Lille Nice", "")])
    assert parsed == [] and len(errors) == 3, (parsed, errors)
    _, parsed, errors, _ = merge_csv_files([("x.csv", "Period,Clock,Team,Cap,Event\n1,7:00,,4,Lille Goal\n")])
    assert parsed == [] and errors  # sans noms d'équipe du match : rien n'est lu


def test_file_without_team_column_reads_team_names_in_the_type_cell():
    """P2-367 bis : aucune colonne équipe, nom d'équipe dans la case de type pour au moins la moitié des actions."""
    text = "Period,Clock,Cap,Event\n1,5:30,4,Lille Goal\n1,5:00,7,Nice Shot - Saved\n1,4:00,9,Turnover\n"
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)], aliases=ALIASES)
    assert [(e['equipe'], e['type'], e['issue']) for e in parsed] == [('A', 'tir', 'but'), ('B', 'tir', 'arret')]
    assert len(errors) == 1 and 'ligne 4' in errors[0]  # action sans équipe : refusée, jamais attribuée
    # Minorité de noms d'équipe : fichier d'une seule équipe probable → refus d'en-tête inchangé (déclarer l'équipe).
    text = "Period,Clock,Cap,Event,Result\n1,5:30,4,Shot,Goal\n1,5:00,7,Lille Shot,Saved\n1,4:00,9,Turnover,\n"
    _, parsed, errors, _ = merge_csv_files([("x.csv", text)], aliases=ALIASES)
    assert parsed == [] and 'colonnes obligatoires absentes : equipe' in errors[0]
