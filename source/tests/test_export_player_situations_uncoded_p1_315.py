"""P1-315 : export CSV par joueuse — colonne « situation » jamais remplie (feuille de buteuses, tirs sans situation) :
buts / tirs en supériorité, contre-attaque, penalty… étaient écrits « 0 » alors que la situation n'est pas codée (le
tableau HTML ne montre que les situations codées et l'export équipes laisse ces lignes vides). Vide = non mesuré."""
import csv
import io

from analytics import events as ev
from analytics.stats_export import players_csv

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _row(text, player):
    S = ev.compute(ev.load_events(text)[0])
    rows = list(csv.DictReader(io.StringIO(players_csv(S).lstrip('﻿'))))
    return next(r for r in rows if r['joueuse'] == player)


def test_situation_columns_blank_when_no_shot_carries_a_situation():
    row = _row(HEAD + '1,7:00,A,4,tir,but,\n1,6:00,A,4,tir,arret,\n2,5:00,B,7,tir,but,\n', '4')
    assert row['buts_jeu_place'] == '1' and row['tirs_jeu_place'] == '2'  # convention : situation vide = jeu placé
    for s in ('superiorite', 'contre_attaque', 'penalty', 'centre', 'coup_franc'):
        assert row[f'buts_{s}'] == '' and row[f'tirs_{s}'] == '', s


def test_situation_columns_keep_real_zeros_when_situations_are_coded():
    row = _row(HEAD + '1,7:00,A,4,tir,but,\n1,6:00,A,9,tir,but,contre_attaque\n2,5:00,B,7,tir,arret,\n', '4')
    assert row['buts_contre_attaque'] == '0' and row['tirs_contre_attaque'] == '0'
    assert row['buts_penalty'] == '0'
