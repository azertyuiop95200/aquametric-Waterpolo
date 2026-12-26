"""P1-1120 : colonnes numérotées « Joueur 1 / Joueur 2 », « Player 1 / Player 2 » ; essai différentiel CSV / XML timeline / JSON.

Avant : « Joueur 1 » non lue = toutes les actions sans joueuse ; « Joueur 2 » / « Player 2 » non lue = passes décisives,
receveuses et provocations perdues (colonne seulement listée « non lue »). La 2e colonne est la colonne documentée
« joueur2 » : son sens dépend du type (passeuse d'un but, receveuse d'une passe, provoqueuse d'une exclusion).
"""
import csv
import io
import json
import random
from xml.sax.saxutils import escape

import pytest

from analytics.app_bridge import merge_csv_files
from analytics.events import compute, load_events

import test_goalkeeper_definitive_differential_p1_1050 as GK
import test_pass_differential_p1_1040 as PASS

ROWS = '1,7:00,A,5,3,tir,but\n1,6:00,A,4,6,passe,reussie\n1,5:00,B,2,9,exclusion,\n'


@pytest.mark.parametrize('header', ['Joueur 1,Joueur 2', 'Player 1,Player 2', 'Joueuse,Joueuse 2', 'Player,Player2',
                                    'joueur,joueur2'])
def test_numbered_player_columns_are_read(header):
    text = f'periode,chrono,equipe,{header},type,issue\n' + ROWS
    _, parsed, errors, _ = merge_csv_files([('a.csv', text.encode())])
    assert not errors, errors
    assert [(p['joueur'], p['joueur2']) for p in parsed] == [('5', '3'), ('4', '6'), ('2', '9')]
    S = compute(load_events(merge_csv_files([('a.csv', text.encode())])[0])[0])
    assert S['joueuses'][('A', '3')]['passes_dec'] == 1
    assert S['joueuses'][('A', '6')]['passes_recues'] == 1
    assert S['joueuses'][('A', '9')]['excl_provoquees'] == 1


GROUP = dict(periode='Period', chrono='Clock', equipe='Team', joueur='Player', issue='Result', situation='Situation',
             x='X', y='Y', joueur2='Player 2', note='Notes', gardienne='Goalkeeper', zone='Zone')
JKEY = dict(periode='period', chrono='clock', equipe='team', joueur='player', type='event', issue='outcome',
            situation='situation', x='x', y='y', joueur2='player2', note='note', gardienne='goalkeeper', zone='zone')


def _convert(text, fmt):
    rows = list(csv.DictReader(io.StringIO(text)))
    if fmt == 'xml':
        inst = []
        for i, r in enumerate(rows):
            labs = ''.join(f'<label><group>{GROUP[k]}</group><text>{escape(v)}</text></label>' for k, v in r.items()
                           if k not in ('type', 'video_s') and v)
            inst.append(f'<instance><ID>{i + 1}</ID><start>{i * 3}</start><end>{i * 3 + 2}</end>'
                        f'<code>{escape(r["type"])}</code>{labs}</instance>')
        return 'm.xml', ('<?xml version="1.0" encoding="utf-8"?><file><ALL_INSTANCES>' + ''.join(inst)
                         + '</ALL_INSTANCES></file>').encode()
    out = [{JKEY[k]: v for k, v in r.items() if v and k != 'video_s'} for r in rows]
    return 'm.json', json.dumps({'events': out}).encode()


def _key(S):
    return json.dumps({'e': S['equipes'], 'j': {str(k): v for k, v in S['joueuses'].items()}}, sort_keys=True, default=str)


def _texts(seed):
    rows, _ = GK.gen(random.Random(seed))
    for form in GK.FORMS:
        yield GK.to_csv(rows, form, random.Random(seed + 1000))
    rows = PASS.gen(random.Random(seed))
    for form in PASS.FORMS:
        yield PASS.to_csv(rows, form)


@pytest.mark.parametrize('fmt', ['xml', 'json'])
def test_same_match_as_csv_xml_or_json_gives_same_stats(fmt):
    bad = []
    for seed in range(3):
        for text in _texts(seed):
            ev, err = load_events(text)
            assert not err, err[:2]
            name, raw = _convert(text, fmt)
            csv_text, _, errors, dups = merge_csv_files([(name, raw)])
            ev2, err2 = load_events(csv_text)
            if errors or err2 or dups or _key(compute(ev)) != _key(compute(ev2)):
                bad.append((seed, errors[:2], err2[:2], dups))
    assert not bad, bad[:3]
