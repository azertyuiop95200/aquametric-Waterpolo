"""P1-897 / P1-898 : journaux d'actions et feuilles de totaux espagnols et italiens. Avant : « Lanzamiento », « Uomo in più »,
« Falta en ataque »… = ligne entière rejetée (but compris) ; la colonne « Gol » d'une feuille italienne n'était pas lue."""
import pytest

from analytics import box_score
from analytics.app_bridge import merge_csv_files, team_aliases

HEAD = 'periodo,tiempo_restante,equipo,gorro,accion,resultado,situacion\n'


def _read(cells):
    cells += ',' * (2 - cells.count(','))
    _csv, rows, errors, _dup = merge_csv_files([('x.csv', (HEAD + f'1,7:00,A,5,{cells}\n').encode())])[:4]
    return rows, ' '.join(errors)


@pytest.mark.parametrize('cells, issue, situation', [
    ('Lanzamiento,Gol', 'but', 'jeu_place'), ('Lanzamiento,Parado', 'arret', 'jeu_place'), ('Tiro,Murato', 'contre', 'jeu_place'),
    ('Gol uomo in più', 'but', 'superiorite'), ('Gol con hombre de más', 'but', 'superiorite'),
    ('Uomo in più,Gol', 'but', 'superiorite'), ('Superioridad,Fuera', 'hors_cadre', 'superiorite'),
    ('Tiro,Gol,Uomo in più', 'but', 'superiorite'), ('Tiro,Gol,Jugadora de más', 'but', 'superiorite'),
    ('Tiro,Gol,Uomo in meno', 'but', 'inferiorite'), ('Tiro,Gol,Ripartenza', 'but', 'contre_attaque'),
    ('Gol de contra', 'but', 'contre_attaque'), ('Tiro,Gol,Parità', 'but', 'jeu_place'),
    ('Tiro,Gol,Falta directa', 'but', 'coup_franc'), ('Lanzamiento de penalti,Gol', 'but', 'penalty'),
    ('Tir,But,H+', 'but', 'superiorite'), ('But sur corner', 'but', 'jeu_place'), ('Barre transversale', 'poteau', 'jeu_place')])
def test_shots(cells, issue, situation):
    rows, errors = _read(cells)
    assert rows and (rows[0]['equipe'], rows[0]['type'], rows[0]['issue'], rows[0]['situation']) == \
        ('A', 'tir', issue, situation), errors


@pytest.mark.parametrize('cells, team, kind', [
    ('Falta en ataque', 'A', 'perte'), ('Fallo in attacco', 'A', 'perte'), ('Palla affondata', 'A', 'perte'),
    ('Pase interceptado', 'A', 'perte'), ('Fuorigioco', 'A', 'perte'), ('Robo de balón', 'A', 'interception'),
    ('Fallo semplice', 'A', 'faute'), ('Falta', 'A', 'faute'), ('Falta de expulsión', 'A', 'exclusion'),
    ('Exclusion commise', 'A', 'exclusion'), ('Expulsión en contra', 'A', 'exclusion'), ('Expulsión a favor', 'B', 'exclusion'),
    ('Expulsión forzada', 'B', 'exclusion'), ('Fallo da rigore', 'A', 'penalty_concede'),
    ('Penalti forzado', 'B', 'penalty_concede'), ('Sprint vinto', 'A', 'sprint'), ('Sprint perso', 'B', 'sprint')])
def test_other_actions_and_their_team(cells, team, kind):
    rows, errors = _read(cells)
    assert rows and (rows[0]['equipe'], rows[0]['type']) == (team, kind), errors


@pytest.mark.parametrize('cells', ['30 segundos', 'Trenta secondi', 'Infrazione 28 secondi', 'Posesión agotada'])
def test_shot_clock(cells):
    rows, errors = _read(cells)
    assert rows and (rows[0]['type'], rows[0]['issue']) == ('perte', 'fin_30s'), errors


def test_brutality_and_definitive_exclusion():
    assert sorted(r['type'] for r in _read('Brutalidad')[0]) == ['exclusion', 'penalty_concede']
    assert 'définitive' in _read('Espulsione definitiva')[0][0]['note']


@pytest.mark.parametrize('cells, why', [
    ('Expulsión recibida', 'obtenue sur'), ('Espulsione subita', 'obtenue sur'), ('Fallo', 'tir raté (espagnol)'),
    ('Falta grave', 'exclusion ou penalty'), ('Autogol', 'contre son camp'), ('Rimbalzo', 'rebond'),
    ('Tarjeta roja', 'carton'), ('Fin de possession', 'sans sa cause'), ('Gol annullato', 'but refusé'),
    ('Gol en contra', 'type inconnu'), ('Tiro,Gol,Contra', 'contre-attaque, ou'), ('Tiro,Sbagliata', 'arrêté ou hors cadre'), ('Rigore,Fallito', 'arrêté ou hors cadre'), ('Uomo in più', 'sans issue')])
def test_unclear_words_are_refused_with_the_reason(cells, why):
    rows, errors = _read(cells)
    assert not rows and why in errors


def _box(header, cells):
    ignored = []
    rows, errors = box_score.parse_files([('f.csv', f'{header}\n{cells}\n')], team_aliases('Nice', 'Lille'), ignored=ignored)
    assert not errors, errors
    return rows[0], ' '.join(ignored)


def test_italian_totals_sheet():
    row, ignored = _box('Squadra;Calottina;Nome;Gol;Tiri;Gol uomo in più;Tiri in porta;Rigori segnati;Assist;Palle perse;'
                        'Palle rubate;Stoppate;Espulsioni guadagnate;Sprint vinti', 'Nice;5;Ana;3;6;1;4;1;2;1;2;1;2;1')
    assert not ignored
    want = dict(buts=3, tirs=6, buts_sup=1, tirs_cadres=4, buts_pen=1, passes_dec=2, pertes=1, interceptions=2, contres=1,
                excl_provoquees=2, sprints=1)
    assert {k: row.get(k) for k in want} == want


def test_spanish_totals_sheet():
    row, ignored = _box('Equipo;Gorro;Goles;Lanzamientos;Goles de penalti;Goles en contraataque;Robos;Bloqueos;'
                        'Pérdidas de balón;Expulsiones provocadas;Penaltis cometidos;Superioridad (goles/tiros)',
                        'Nice;5;4;7;1;1;2;1;3;2;1;1/3')
    assert not ignored
    want = dict(buts=4, tirs=7, buts_pen=1, buts_ca=1, interceptions=2, contres=1, pertes=3, excl_provoquees=2,
                penalties_concedes=1, buts_sup=1, tirs_sup=3)
    assert {k: row.get(k) for k in want} == want


@pytest.mark.parametrize('header', ['Recuperi', 'Espulsioni subite', 'Rigori', 'Falli', 'Controfalli', 'Penaltis', 'Faltas'])
def test_unclear_total_header_is_listed_not_guessed(header):
    row, ignored = _box('Squadra;Calottina;Reti;Tiri;' + header, 'Nice;5;3;6;2')
    assert header in ignored and set(row) == {'equipe', 'joueur', 'nom', 'buts', 'tirs'}
