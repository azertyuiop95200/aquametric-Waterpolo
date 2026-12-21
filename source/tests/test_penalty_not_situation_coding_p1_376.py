"""P1-376 : un tir de penalty ne prouve pas qu'une source code les situations de jeu.

Avant : deux fichiers de stats sans colonne « situation » (P1-P2 et P3-P4), le second avec une ligne « penalty » :
la situation « penalty » (tirée du TYPE d'action) faisait croire que le second fichier codait les situations -> buts
de P1-P2 « Situation non codée », buts de P3-P4 « Jeu placé (6c6) » (incohérent, jeu placé inventé), et le résumé
tactique n'avertissait plus que les situations ne sont pas codées. Un seul fichier avec un penalty : contre-attaque /
supériorité « 0 » exportés comme mesurés pour chaque joueuse.
"""
import csv
import io

from analytics.app_bridge import merge_csv_files
from analytics.events import compute, load_events
from analytics.report import goals_table
from analytics.stats_export import players_csv

Q12 = ("periode,chrono,equipe,joueur,type,issue\n"
       "1,7:00,A,5,tir,but\n1,6:00,B,3,tir,arret\n2,4:00,A,7,tir,but\n2,3:00,B,9,tir,but\n")
Q34 = ("periode,chrono,equipe,joueur,type,issue\n"
       "3,6:00,B,3,tir,but\n4,2:00,A,11,tir,but\n4,1:00,B,3,penalty,but\n")


def test_penalty_file_does_not_make_other_file_uncoded():
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("q12.csv", Q12), ("q34.csv", Q34)], conflicts=conflicts)
    assert not errors
    sits = sorted({e['situation'] for e in parsed if e['type'] == 'tir'})
    # mêmes règles pour les deux fichiers : aucun ne code de situation (le penalty reste un penalty)
    assert sits == ['jeu_place', 'penalty'], sits
    assert not any('sans situation codée' in c for c in conflicts)


def test_real_situation_column_still_marks_other_source_uncoded():
    coded = ("periode,chrono,equipe,joueur,type,issue,situation\n"
             "1,7:00,A,5,tir,but,superiorite\n1,6:00,B,3,tir,arret,\n")
    conflicts = []
    _, parsed, _, _ = merge_csv_files([("q12.csv", coded), ("q34.csv", Q34)], conflicts=conflicts)
    by = {(e['periode'], e['equipe'], e['joueur']): e['situation'] for e in parsed if e['type'] == 'tir'}
    assert by[(3, 'B', '3')] == 'non_codee' and by[(4, 'B', '3')] == 'penalty'
    assert any('sans situation codée' in c for c in conflicts)


def _summary(text):
    events, _ = load_events(text)
    return compute(events)


def test_single_file_penalty_only_keeps_situations_unmeasured():
    text, _, _, _ = merge_csv_files([("q34.csv", Q34)])
    S = _summary(text)
    assert S['situations_tirs_codees'] is False and S['tirs_penalty_codes'] is True
    rows = list(csv.reader(io.StringIO(players_csv(S).lstrip('\ufeff'))))
    head = rows[0]
    row = next(r for r in rows[1:] if r[1] == '3')
    cell = lambda name: row[head.index(name)]
    assert cell('buts_penalty') == '1'           # penalty toujours mesuré
    assert cell('buts_contre_attaque') == ''     # pas « 0 » inventé
    assert cell('buts_superiorite') == ''
    assert 'situationsJeuPlaceDefaut' in goals_table(S)


def test_coded_situations_no_default_note():
    text, _, _, _ = merge_csv_files([("x.csv", "periode,chrono,equipe,joueur,type,issue,situation\n"
                                               "1,7:00,A,5,tir,but,contre_attaque\n1,6:00,A,4,tir,but,\n")])
    S = _summary(text)
    assert S['situations_tirs_codees'] is True
    assert 'situationsJeuPlaceDefaut' not in goals_table(S)
