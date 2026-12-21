"""P1-894 : termes français courants (contre-faute, balle coulée, zone plus, homme en plus, attaque placée…) lus comme leurs
équivalents anglais ; avant, « type inconnu » ou « situation inconnue », et la ligne entière (but compris) était rejetée.
P1-895 : « point » anglais (poste 3, au plus loin) n'est pas la « pointe » française (avant-centre à 2 m)."""
import pytest

from analytics.app_bridge import merge_csv_files

HEAD = 'periode,chrono,equipe,bonnet,type,issue,situation\n'


def _read(cells):
    cells += ',' * (2 - cells.count(','))
    _csv, rows, errors, _dup = merge_csv_files([('x.csv', (HEAD + f'1,7:00,A,5,{cells}\n').encode())])[:4]
    return (rows[0] if rows else None), errors


@pytest.mark.parametrize('cells', ['Contre-faute', 'Contre faute', 'Contrefaute', 'Faute,contre-faute', 'Counter foul',
                                   'Controfallo', 'Balle coulée', 'Ballon coulé', 'Hors-jeu 2m', '2m violation'])
def test_turnovers(cells):
    row, errors = _read(cells)
    assert row and (row['equipe'], row['joueur'], row['type']) == ('A', '5', 'perte'), errors


@pytest.mark.parametrize('issue', ['contre-faute', 'balle coulée', 'passe interceptée'])
def test_possession_ends(issue):
    row, errors = _read('Possession,' + issue)
    assert row and (row['type'], row['issue']) == ('possession', 'perte'), errors


SITUATIONS = {'superiorite': ['zone plus', 'Zone +', 'homme en plus', 'sup num'], 'inferiorite': ['zone moins', 'homme en moins'],
              'jeu_place': ['attaque placée', 'placé'], 'contre_attaque': ['en contre'], 'coup_franc': ['Direct Shot']}


@pytest.mark.parametrize('want, word', [(k, w) for k, v in SITUATIONS.items() for w in v])
def test_situation_column(want, word):
    row, errors = _read('Tir,But,' + word)
    assert row and (row['type'], row['issue'], row['situation']) == ('tir', 'but', want), errors


@pytest.mark.parametrize('cells, issue, situation', [
    ('Zone plus,But', 'but', 'superiorite'), ('Zone +,Arrêt', 'arret', 'superiorite'), ('But en zone plus', 'but', 'superiorite'),
    ('Tir homme en plus,Hors cadre', 'hors_cadre', 'superiorite'), ('But en zone moins', 'but', 'inferiorite'),
    ('Attaque placée,But', 'but', 'jeu_place'), ('But en contre', 'but', 'contre_attaque'),
    ('Direct Shot - Goal', 'but', 'coup_franc'), ('Coup franc,But', 'but', 'coup_franc')])
def test_shots_written_in_the_type_cell(cells, issue, situation):
    row, errors = _read(cells)
    assert row and (row['type'], row['issue'], row['situation']) == ('tir', issue, situation), errors


@pytest.mark.parametrize('cells, reason', [
    ('Zone plus', 'sans issue'), ('Coup franc', 'sans issue'), ('Tir en contre', 'jamais deviné'),
    ('But refusé', 'ne compte pas au score'), ('Faute personnelle', 'exclusion ou penalty'),
    ('Changement volant', 'entrée ou sortie'), ('VAR review', 'revue vidéo')])
def test_unclear_words_are_refused_with_a_reason(cells, reason):
    row, errors = _read(cells)
    assert row is None and reason in str(errors) and 'type inconnu' not in str(errors)


def test_zone_alone_is_not_a_power_play():
    assert _read('Tir,But,zone')[0] is None  # défense en zone : autre sens


def test_english_point_is_not_the_french_pointe():
    assert _read('Point Shot,Goal')[0]['zone'] == 'extérieur axe' == _read('Shot - Point,Saved')[0]['zone']
    assert _read('Tir pointe,But')[0]['zone'] == 'pointe'


@pytest.mark.parametrize('role, family', [
    ('Pointe', 'centre'), ('Centre forward', 'centre'), ('Point', 'point'), ('Arrière', 'point'), ('Contre-pointe', 'centre-back'),
    ('Centre defender / contre-pointe', 'centre-back'), ('Défenseure de pointe', 'centre-back'), ('Aile gauche', 'wing'), ('Ailière', 'wing'), ('Gardienne', 'goalkeeper')])
def test_role_family(role, family):
    from services.performance_intelligence import _role_family
    assert _role_family(role) == family


def test_far_zone_is_never_labelled_pointe():
    from pathlib import Path

    from services.ultimate_analytics import ZONE_LABELS
    assert ZONE_LABELS['point'] == 'Arrière (face au but)'
    root = Path(__file__).resolve().parents[1]
    for name in ('static/elite-analyst.js', 'templates/url_analysis.html', 'templates/analysis_shot_maps.html'):
        text = (root / name).read_text(encoding='utf-8')
        assert "'point','Pointe'" not in text and '"point">Pointe' not in text and "225,'Pointe'" not in text, name
        assert 'Arrière' in text, name
