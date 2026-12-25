"""P2-1410 : en-têtes de gabarit avec les valeurs attendues entre parenthèses (« Équipe (A/B) », « Période (1-4) »)."""
from analytics.app_bridge import _canon_header, merge_csv_files


def test_value_hints_are_removed_from_known_headers():
    assert _canon_header('Période (1-4)') == 'periode'
    assert _canon_header('Équipe (A/B)') == 'equipe'
    assert _canon_header('Résultat (but/arrêt/raté)') == 'resultat'
    assert _canon_header('Action (tir, exclusion…)') == 'action'
    assert _canon_header('Cap (1-13)') == 'cap'
    assert _canon_header('Equipe (nom)') == 'equipe'
    assert _canon_header('Situation (sup / inf / jeu placé)') == 'situation'


def test_hints_that_change_the_meaning_are_kept():
    assert _canon_header('Joueuse (passeuse/receveuse)') == 'joueuse_(passeuse/receveuse)'  # nomme une autre colonne
    assert _canon_header('Joueur (passeur)') == 'joueur_(passeur)'  # rôle, pas une liste de valeurs
    assert _canon_header('Chrono (min)') == 'chrono_(min)'  # minutes : jamais lues comme le chrono
    assert _canon_header('Temps (1-8)') == 'temps_(1_8)'  # temps : règles P2-1408 / sens demandé


def test_template_journal_imported():
    text = ("Période (1-4),Chrono,Équipe (A/B),Bonnet (n°),Action (tir/exclusion/faute),Résultat (but/arrêt/raté)\n"
            "1,7:30,A,5,tir,but\n1,6:10,B,9,exclusion,\n")
    csv_text, _rows, errors, _dup = merge_csv_files([('gabarit.csv', text)])[:4]
    assert errors == []
    lines = csv_text.strip().splitlines()[1:]
    assert lines[0].startswith('1,7:30,A,5,tir,but') and lines[1].startswith('1,6:10,B,9,exclusion')
