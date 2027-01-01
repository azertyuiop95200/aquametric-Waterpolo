"""P2-935 à P1-941 : colonne « Nombre » datée, notes de téléphone, totaux d'équipes par mi-temps, action annulée, temps écoulé du match, minute ou vidéo seule."""
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import free_text, team_periods, untimed_journal
from analytics.app_bridge import merge_csv_files, team_aliases, team_goal_sheet
from analytics.structured import flatten_unread

ALIASES = team_aliases('Granville', 'Cherbourg')


def _merge(text, name='j.csv', **options):
    said = []
    _t, rows, errors, _d = merge_csv_files([(name, text)], aliases=ALIASES, conflicts=said, **options)
    return rows, errors, said


def test_count_column_with_a_clock():
    rows, errors, said = _merge('Quart;Chrono;Équipe;Bonnet;Action;Nombre\n1;7:30;Granville;5;But;1\n1;6:00;Granville;7;Perte;2\n2;5:00;Cherbourg;4;Perte;0\n2;4:00;Cherbourg;4;But;\n')
    assert not errors and [(e['equipe'], e['joueur'], e['type']) for e in rows] == [('A', '5', 'tir'), ('A', '7', 'perte'), ('A', '7', 'perte'), ('B', '4', 'tir')]
    assert not any('autre bonnet' in str(e.get('note')) for e in rows) and any('1 action de plus' in s for s in said)
    ranks = _merge('Nb;Quart;Chrono;Équipe;Bonnet;Action\n1;1;7:30;Granville;5;But\n2;1;6:00;Granville;7;Perte\n3;2;5:00;Cherbourg;4;But\n')
    assert len(ranks[0]) == 3
    bare = untimed_journal.read([('j.csv', 'Nb;Quart;Équipe;Bonnet;Action\n1;1;Granville;5;But\n2;1;Cherbourg;4;But\n3;2;Granville;7;Perte\n')], ALIASES)
    assert bare['actions'] == 3
    bad = _merge('Quart;Chrono;Équipe;Bonnet;Action;Nombre\n1;7:30;Granville;5;Perte;2\n1;6:00;Granville;7;Bidule;1\n')
    assert len(bad[1]) == 1 and 'ligne 3' in bad[1][0]


@pytest.mark.parametrize('note, counted', [('annulé', False), ('But refusé', False), ("Annulé par l'arbitre", False), ('hors match', False), ('penalty annulé', False),
                                           ('après un but annulé', True), ('penalty refusé avant', True), ('lob', True), ('', True)])
def test_cancelled_action_is_not_counted(note, counted):
    rows, errors, _ = _merge(f'Quart;Chrono;Équipe;Bonnet;Action;Commentaire\n1;7:00;Granville;5;But;{note}\n1;5:00;Cherbourg;4;Perte;\n')
    assert len(rows) == 1 + counted
    assert counted or 'non comptée' in errors[0] and 'ligne 2' in errors[0]


MATCH = [('1', '1:30'), ('2', '9:10'), ('3', '17:00'), ('4', '25:10')]


def test_time_elapsed_since_the_start_of_the_match():
    with_quarter = 'Quart;Temps écoulé;Équipe;Bonnet;Action\n' + ''.join(f'{q};{t};Granville;5;But\n' for q, t in MATCH)
    alone = 'Temps;Équipe;Bonnet;Action\n' + ''.join(f'{t};Granville;5;But\n' for _q, t in MATCH)
    for text, options in ((with_quarter, {}), (alone, {'time_column': 'temps_ecoule'})):
        rows, errors, said = _merge(text, **options)
        assert not errors and [(e['periode'], e['chrono']) for e in rows] == [(1, 390), (2, 410), (3, 420), (4, 410)]
        assert any('depuis le début du match' in s for s in said)
    assert any('quart déduit' in s for s in said)
    seven = _merge(alone, time_column='temps_ecoule', period_s=420)[0]
    assert [(e['periode'], e['chrono']) for e in seven] == [(1, 330), (2, 290), (3, 240), (4, 170)]


@pytest.mark.parametrize('text', [
    'Quart;Temps écoulé;Équipe;Bonnet;Action\n1;1:30;A;5;But\n2;9:10;A;5;But\n3;4:00;A;5;But\n',  # deux façons d'écrire : rien n'est ramené
    'Temps écoulé;Équipe;Bonnet;Action\n1:30;A;5;But\n9:10;A;5;But\n17:00;A;5;But\n',  # s'arrête au 3e quart
    'Temps écoulé;Équipe;Bonnet;Action\n1:30;A;5;But\n26:10;A;5;But\n17:00;A;5;But\n', 'Temps écoulé;Équipe;Bonnet;Action\n1:30;A;5;But\n59:00;A;5;But\n'])
def test_doubtful_match_time_is_not_converted(text):
    rows, errors, said = _merge(text)
    assert errors and not any('depuis le début' in s for s in said)


def test_time_already_in_the_quarter_is_unchanged():
    rows, errors, said = _merge('Quart;Temps écoulé;Équipe;Bonnet;Action\n1;1:30;A;5;But\n2;1:10;A;5;But\n')
    assert [(e['periode'], e['chrono']) for e in rows] == [(1, 390), (2, 410)] and not errors and not said


HALVES = {'A': {'buts': 9, 'tirs': 25}, 'B': {'buts': 5, 'tirs': 19}}


@pytest.mark.parametrize('text', [
    'Statistique;Granville MT1;Granville MT2;Cherbourg MT1;Cherbourg MT2\nButs;5;4;3;2\nTirs;12;13;10;9\n',
    ';Granville;;Cherbourg;\n;1re mi-temps;2e mi-temps;1re mi-temps;2e mi-temps\nButs;5;4;3;2\nTirs;12;13;10;9\n',
    'Équipe;Mi-temps;Buts;Tirs\nGranville;1;5;12\nGranville;2;4;13\nCherbourg;1;3;10\nCherbourg;2;2;9\n',
    '1re mi-temps\nStatistique;Granville;Cherbourg\nButs;5;3\nTirs;12;10\n2e mi-temps\nStatistique;Granville;Cherbourg\nButs;4;2\nTirs;13;9\n'])
def test_team_totals_by_half(text):
    found = team_periods.read(text, ALIASES)
    assert {T: found[T] for T in 'AB'} == HALVES and 'periodes' not in found and 'deux mi-temps' in found['non_lus'][0]
    # P2-2452 : le score de chaque mi-temps est gardé (contrôle de chaque mi-temps contre le codage)
    assert team_goal_sheet(text, ALIASES) == {'A': 9, 'B': 5, 'mi_temps': {1: {'A': 5, 'B': 3}, 2: {'A': 4, 'B': 2}}}


def test_team_halves_that_prove_nothing():
    assert team_periods.read('Mi-temps;Granville;Cherbourg\n1;3;2\n2;5;4\n', ALIASES) is None  # 5-4 en 2e mi-temps, ou score cumulé ?
    assert team_periods.read('Mi-temps;Granville;Cherbourg\n1;3;2\n2;5;4\nTotal;5;4\n', ALIASES)['A']['buts'] == 5
    assert team_periods.read('Statistique;Granville MT1;Granville MT2;Cherbourg MT1;Cherbourg MT2\nButs;5;;3;2\n', ALIASES) is None


NOTES = ('Granville - Cherbourg 20/12/2026\nQ1\n7:30 But Granville 5\n6:10 Exclusion Cherbourg 4\n5:55 But en supériorité Granville n°7 Léa\n'
         '- 4:00 But refusé Granville 5\nQ2\n5:00 Tir arrêté Granville 7\n')


def test_phone_notes_become_a_journal():
    flat = flatten_unread([('notes.txt', NOTES.encode())], ALIASES)[0][1].decode()
    rows, errors, _ = _merge(flat, 'notes.txt', time_column='chrono')
    assert [(e['periode'], e['equipe'], e['joueur'], e['type'], e['issue']) for e in rows] == [
        (1, 'A', '5', 'tir', 'but'), (1, 'B', '4', 'exclusion', ''), (1, 'A', '7', 'tir', 'but'), (2, 'A', '7', 'tir', 'arret')]
    assert len(errors) == 1 and 'ligne 6' in errors[0]  # le but refusé est listé, à sa ligne du fichier
    assert 'choisir à l\'import le sens' in _merge(flat, 'notes.txt')[1][0]  # 7:30 : restant ou écoulé, jamais deviné


def test_phone_notes_totals():
    assert free_text.convert('5 Ana : 3 buts, 5 tirs\n7 Léa 1 but et 2 tirs\n', ALIASES) == 'Bonnet;Nom;Buts;Tirs\n5;Ana;3;5\n7;Léa;1;2\n'
    assert free_text.convert('Granville\n5 Ana : 3 buts\nCherbourg\n4 : 2 buts\n', ALIASES) == 'Équipe;Bonnet;Nom;Buts\nGranville;5;Ana;3\nCherbourg;4;;2\n'


@pytest.mark.parametrize('text', [
    'Ana : 3 buts\nLéa : 2 buts (1 pen)\n', '5 Ana : 3 buts\n7 Léa : a bien joué, 2 buts\n', '5 Ana : 3 buts, 2 buts\n7 Léa : 1 but\n', 'Bonjour\nVoici mes notes\n',
    'Équipe,Bonnet,Buts\nA,5,3\nA,7,2\n', 'periode,chrono,equipe,type\n1,7:30,A,but\n', '5 Ana : 3 buts\n'])
def test_doubtful_notes_are_left_alone(text):
    assert free_text.convert(text, ALIASES) is None


def test_whole_minutes_and_video_time_only_are_counted_when_allowed():
    minute = 'Minute;Équipe;Bonnet;Action\n2;Granville;5;But\n9;Cherbourg;4;But\n30;Granville;5;Perte\n'
    video = 'Temps vidéo;Équipe;Bonnet;Action\n0:01:30;Granville;5;But\n0:25:10;Cherbourg;4;But\n'
    clips = 'Start;End;Team;Player;Action\n90;95;Granville;5;Goal\n1300;1306;Cherbourg;4;Goal\n'
    xml = ('<file><ALL_INSTANCES>' + ''.join(f'<instance><ID>{i}</ID><start>{s}</start><end>{s + 8}</end><code>{c}</code></instance>'
                                             for i, (s, c) in enumerate([(12, 'Granville But'), (80, 'Cherbourg But')], 1)) + '</ALL_INSTANCES></file>')
    for name, text, word in (('m.csv', minute, 'Minute'), ('v.csv', video, 'temps vidéo'), ('c.csv', clips, 'temps vidéo'), ('t.xml', xml.encode(), 'temps vidéo')):
        found = untimed_journal.read([(name, text)], ALIASES, loose=('minute', 'video'))
        assert (found['equipes']['A']['buts'], found['equipes']['B']['buts']) == (1, 1) and word in found['notes'][0] and 'periodes' not in found['equipes'], name
        if name != 't.xml':
            assert untimed_journal.read([(name, text)], ALIASES) is None
    assert untimed_journal.read([('v.csv', video)], ALIASES, loose=('minute',)) is None  # tableau lu : ces actions seront datées
    chrono = 'Quart;Temps;Équipe;Bonnet;Action\n1;3:20;Granville;5;But\n'
    assert untimed_journal.read([('j.csv', chrono)], ALIASES, loose=('minute', 'video')) is None


def test_notes_file_through_the_import_page():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "I", "email": f"{uuid.uuid4().hex}@example.com", "password": "password123"})
    r = client.post("/stats/import/new", data={"team_name": "Granville", "opponent": "Cherbourg", "match_date": "2026-12-20", "colonne_temps": "chrono"},
                    files=[("files", ("notes.txt", NOTES.encode(), "text/plain"))], follow_redirects=False)
    assert r.status_code == 303, r.text
    assert "2 – 0" in client.get(r.headers["location"]).text


@pytest.mark.parametrize('column, yes, no', [('Statut', 'Validé', 'Annulé'), ('Validé', 'oui', 'non'), ('Annulé', '', 'x'), ('valid', 'true', 'false'), ('Statut', '', 'But refusé')])
def test_status_column(column, yes, no):
    head = f'Quart;Chrono;Équipe;Bonnet;Action;{column}\n'
    rows, errors, _ = _merge(f'{head}1;7:00;Granville;5;But;{yes}\n1;6:00;Granville;7;But;{no}\n')
    assert [e['joueur'] for e in rows] == ['5'] and len(errors) == 1 and 'annulée' in errors[0] and 'ligne 3' in errors[0]


def test_status_column_that_says_nothing_or_something_else():
    head = 'Quart;Chrono;Équipe;Bonnet;Action;Validé\n'
    assert len(_merge(f'{head}1;7:00;Granville;5;But;non\n1;6:00;Granville;7;But;non\n')[0]) == 2
    rows, errors, said = _merge(head.replace('Validé', 'Statut') + '1;7:00;Granville;5;But;titulaire\n1;6:00;Granville;7;But;remplaçante\n')
    assert len(rows) == 2 and not errors and any('Statut' in s for s in said)


def test_staff_line_is_not_a_player():
    from analytics import box_score
    text = 'Équipe;Bonnet;Nom;Buts;Tirs\nGranville;5;Ana;3;5\nGranville;;Coach Paul;0;0\nGranville;;Entraîneur : Marie;;\nGranville;;Kinesa Trainerova;0;1\nCherbourg;4;Eva;1;2\n'
    rows, errors = box_score.parse_files([('s.csv', text)], ALIASES)
    assert not errors and [r['nom'] for r in rows] == ['Ana', 'Kinesa Trainerova', 'Eva']


@pytest.mark.parametrize('a, b', [('Score A', 'Score B'), ('Score Granville', 'Score Cherbourg'), ('score_home', 'score_away')])
def test_running_score_in_two_columns_is_checked(a, b):
    head = f'Quart;Chrono;Équipe;Bonnet;Action;{a};{b}\n1;7:00;Granville;5;But;1;0\n1;6:00;Cherbourg;4;But;1;1\n'
    assert not _merge(head)[2]
    rows, errors, said = _merge(head + '1;5:00;Granville;5;But;3;1\n')
    assert len(rows) == 3 and not errors and any(s.startswith('colonne score') for s in said)


def test_cap_colour_as_team_and_half_instead_of_quarter():
    colour = 'Quart;Chrono;Couleur;Bonnet;Action\n1;7:00;Blanc;5;But\n1;6:00;Bleu;4;But\n'
    rows, errors, _d = merge_csv_files([('j.csv', colour)], aliases=team_aliases('Granville', 'Cherbourg', 'blanc'))[1:]
    assert not errors and sorted(e['equipe'] for e in rows) == ['A', 'B']
    assert not _merge(colour)[0] and 'Notre équipe' in _merge(colour)[1][0]  # couleur portée : à déclarer
    both = _merge('Quart;Chrono;Équipe;Couleur;Bonnet;Action\n1;7:00;Granville;Blanc;5;But\n')
    assert len(both[0]) == 1 and not both[1]
    assert 'mi-temps ne dit pas le quart' in _merge('Mi-temps;Chrono;Équipe;Bonnet;Action\n1;7:00;Granville;5;But\n')[1][0]


def test_more_phone_notes():
    chat = '[20/12/2026 18:03] Marie: Q1 7:30 but Granville 5 (passe de 7)\n[20/12/2026 18:05] Marie: Q1 6:30 but Cherbourg 4\n[20/12/2026 18:07] Marie: Q2 5:30 passe 7 Granville\n'
    flat = free_text.convert(chat, ALIASES).split('\n')
    assert flat[1] == '1;7:30;Granville;5;but;7' and flat[2] == '1;6:30;Cherbourg;4;but;'
    assert flat[3].endswith('Q2 5:30 passe 7 Granville;')  # passe sans issue : refusée et listée, jamais comptée comme une passe décisive
    scored = free_text.convert('Mi-temps 5-3\nGranville\n5 Ana : 3 buts\n7 Léa : 1 but\nCherbourg\n4 Eva : 2 buts\nScore final 4-2\n', ALIASES)
    assert 'Granville;5;Ana;3' in scored and 'Score final 4-2 (score non lu)' in scored
    assert free_text.convert('Équipe   Bonnet  Buts\nGranville   5   3\nCherbourg   4   2\n', ALIASES) == 'Équipe;Bonnet;Buts\nGranville;5;3\nCherbourg;4;2\n'
