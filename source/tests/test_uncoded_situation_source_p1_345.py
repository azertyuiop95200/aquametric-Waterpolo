"""P1-345 : import de deux fichiers d'un même match, l'un avec la colonne « situation » (P1-P2), l'autre sans (P3-P4).
Les tirs du second étaient comptés « Jeu placé (6c6) » (cellule vide = valeur par défaut) : tableau par situation gonflé
(Granville « jeu placé 2/5 » au lieu de 1/3) et buts de P3-P4 listés « Jeu placé (6c6) ». Leur situation est inconnue."""
from analytics.app_bridge import merge_csv_files
from analytics.events import NOT_CODED, compute, load_events

WITH_SIT = ("periode,chrono,equipe,joueur,type,issue,situation\n1,07:40,A,4,tir,but,jeu_place\n"
            "1,04:50,A,5,tir,but,superiorite\n2,07:00,A,4,tir,hors_cadre,jeu_place\n2,03:00,A,8,tir,contre,jeu_place\n")
NO_SIT = "periode,chrono,equipe,joueur,type,issue\n3,06:00,A,4,tir,but\n3,05:00,A,4,tir,arret\n4,01:00,B,7,tir,but\n"


def _merge(files):
    conflicts = []
    text, parsed, errors, _ = merge_csv_files(files, conflicts=conflicts)
    assert not errors, errors
    return text, parsed, conflicts


def test_shots_of_a_source_without_situation_are_not_counted_as_set_play():
    for files in ([("p12.csv", WITH_SIT), ("p34.csv", NO_SIT)], [("p34.csv", NO_SIT), ("p12.csv", WITH_SIT)]):
        text, parsed, conflicts = _merge(files)
        late = [e for e in parsed if e['periode'] >= 3]
        assert late and all(e['situation'] == NOT_CODED for e in late)
        assert any("3 tirs sans situation codée (p34.csv)" in c for c in conflicts), conflicts
        events, _ = load_events(text)
        S = compute(events)['equipes']
        assert S['A']['par_situation']['jeu_place']['tirs'] == 3 and S['A']['par_situation']['jeu_place']['buts'] == 1
        assert S['A']['par_situation'][NOT_CODED] == dict(tirs=2, buts=1, pct=50.0)
        assert 'jeu_place' not in S['B']['par_situation']


def test_no_source_codes_a_situation_nothing_changes():
    _, parsed, conflicts = _merge([("p34.csv", NO_SIT)])
    assert all(e['situation'] == 'jeu_place' for e in parsed)
    assert not any("situation non codée" in c for c in conflicts)
    events, _ = load_events(_merge([("p34.csv", NO_SIT)])[0])
    assert compute(events)['situations_tirs_codees'] is False


def test_uncoded_situation_shot_still_inherits_a_coded_possession_situation():
    rows = ("periode,chrono,equipe,joueur,type,issue,situation\n1,05:00,A,,possession,but,superiorite\n"
            "1,04:50,A,5,tir,but,non_codee\n")
    events, errors = load_events(rows)
    assert not errors
    shot = next(e for e in events if e['type'] == 'tir')
    assert shot['situation'] == 'superiorite' and shot.get('situation_heritee')
