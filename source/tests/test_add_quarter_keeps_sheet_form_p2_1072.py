"""P2-1072 : quarts d'une même feuille importés un par un (mode « Ajouter ») = mêmes statistiques qu'importés ensemble.

Avant : un quart sans contre-attaque ni supériorité écrite, ajouté après (ou avant) un quart qui en code, rendait ses tirs « situation non codée »
(codage existant sans forme connue) ; importés ensemble, ils sont « jeu placé » (P1-963). La forme (en-tête lu, équipe) des feuilles d'un quart est
maintenant enregistrée avec le codage et réutilisée. Sans forme enregistrée, ou fichier complet d'un autre staff, rien n'est supposé (P1-345)."""
import os
import uuid
import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import events as ev
from analytics.app_bridge import merge_csv_files
from analytics import bundle
from analytics.stats_export import players_csv, teams_csv
from test_same_match_same_numbers_p1_963 import ALIASES, NAMES, _match, _stats, _text


def _quarters(rows):
    return {q: [x for x in rows if x[0] == q] for q in range(1, 5)}


def _add_one_by_one(files, prior=None, label='codage existant'):
    """Simule « Ajouter » : chaque fichier fusionné avec le codage enregistré, la forme gardée d'un import à l'autre."""
    text, said = None, []
    for name, raw in files:
        sources = ([(label, text)] if text is not None else []) + bundle.prepare([(name, raw.encode())], ALIASES)
        out = {}
        text, rows, errors, _dup = merge_csv_files(sources, aliases=ALIASES, conflicts=said,
                                                   prior_forms=dict(prior, label=label) if prior else None, forms_out=out)
        assert errors == []
        prior = out
    stats = ev.compute(rows, None, NAMES)
    return (players_csv(stats), teams_csv(stats)), said, rows


def _coded_and_plain(seed):
    """Un match dont un quart n'écrit aucune situation (« But », « Tir arrêté »…) et un autre en écrit."""
    rows = _match(seed)
    quarters = _quarters(rows)
    plain = lambda part: [(q, t, T, c, k, w.replace(' CA', '').replace(' 6c5', '')) for q, t, T, c, k, w in part]
    quarters[2] = plain(quarters[2])
    quarters[4] = plain(quarters[4])
    return quarters


@pytest.mark.parametrize('seed', [0, 1, 4, 9])
@pytest.mark.parametrize('order', [(1, 2, 3, 4), (2, 1, 4, 3), (4, 3, 2, 1), (2, 4, 1, 3)])
def test_quarters_added_one_by_one_equal_quarters_imported_together(seed, order):
    quarters = _coded_and_plain(seed)
    files = [(f'Q{q}.csv', _text(quarters[q])) for q in order]
    want = _stats(files)
    got, said, _rows = _add_one_by_one(files)
    assert got == want
    assert not any('sans situation codée' in c for c in said)


def test_team_quarters_added_one_by_one_equal_together():
    quarters = _coded_and_plain(3)
    side = lambda T, part: [x for x in part if x[2] == T]
    files = [(f'{NAMES[T]} Q{q}.csv', _text(side(T, quarters[q]))) for q in (2, 1, 3, 4) for T in 'AB']
    assert _add_one_by_one(files)[0] == _stats(files)


def test_other_team_quarter_does_not_code_existing_team_sheet():
    """Codage existant = un quart de Cherbourg sans situation ; on ajoute un quart de Granville qui en code : Cherbourg reste « non codée »."""
    rows = [(1, 300, 'B', '4', 'but', 'But'), (2, 400, 'A', '5', 'but', 'But CA')]
    _got, said, kept = _add_one_by_one([('Cherbourg Q1.csv', _text(rows[:1])), ('Granville Q2.csv', _text(rows[1:]))])
    assert [r.get('situation') for r in kept if r.get('periode') == 1] == ['non_codee'] or any('sans situation codée' in c for c in said)


def test_full_file_of_another_staff_is_still_not_coded():
    """Codage existant = un fichier complet sans situation (aucune forme de quart) ; quart ajouté avec situations : P1-345 inchangé."""
    rows = [(1, 300, 'A', '4', 'but', 'But'), (2, 400, 'A', '5', 'but', 'But CA')]
    _got, said, _kept = _add_one_by_one([('match.csv', _text(rows[:1])), ('Q2.csv', _text(rows[1:]))])
    assert any('sans situation codée' in c and 'codage existant' in c for c in said)


def test_no_saved_form_keeps_previous_behaviour():
    rows = [(1, 300, 'A', '4', 'but', 'But CA'), (2, 400, 'A', '5', 'but', 'But')]
    text = merge_csv_files([('Q1.csv', _text(rows[:1]))], aliases=ALIASES)[0]
    said = []
    merge_csv_files([('codage existant', text), ('Q2.csv', _text(rows[1:]))], aliases=ALIASES, conflicts=said)
    assert any('sans situation codée' in c and 'Q2.csv' in c for c in said)


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21072-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def _post(client, match_id, name, text, mode):
    r = client.post(f"/matches/{match_id}/codage/import", data={"mode": mode, "equipe_a": NAMES['A'], "equipe_b": NAMES['B']},
                    files=[("files", (name, text.encode(), "text/csv"))], headers={"accept": "application/json"})
    assert r.status_code == 200, r.text
    return r.json()


def _situations(match_id):
    from db import SessionLocal
    from match_stats_models import MatchStatCoding
    from sqlalchemy import select
    import csv as _csv, io
    db = SessionLocal()
    try:
        text = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == match_id)).csv_text
    finally:
        db.close()
    return sorted((r['periode'], r['chrono'], r.get('situation') or '') for r in _csv.DictReader(io.StringIO(text)) if r['type'] == 'tir')


def test_route_add_quarters_one_by_one_equals_replace_with_all():
    rows = [(1, 400, 'A', '5', 'but', 'But CA'), (1, 300, 'B', '4', 'tir', 'Tir arrêté'), (2, 350, 'A', '7', 'but', 'But'), (2, 200, 'B', '3', 'but', 'But')]
    quarters = _quarters(rows)
    client = _client()
    r = client.post("/stats/import/new", files=[("files", ("Q2.csv", _text(quarters[2]).encode(), "text/csv"))],
                    data={"team_name": NAMES['A'], "category": "Women", "opponent": NAMES['B']}, follow_redirects=False)
    assert r.status_code == 303, r.text
    one_by_one = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    said = _post(client, one_by_one, 'Q1.csv', _text(quarters[1]), 'ajouter')
    assert not any('sans situation codée' in c for c in said['conflits']), said['conflits']
    r = client.post("/stats/import/new", files=[("files", ("Q1.csv", _text(quarters[1]).encode(), "text/csv")),
                                                ("files", ("Q2.csv", _text(quarters[2]).encode(), "text/csv"))],
                    data={"team_name": NAMES['A'], "category": "Women", "opponent": NAMES['B']}, follow_redirects=False)
    together = int(r.headers["location"].split("/matches/")[1].split("/")[0])
    assert _situations(one_by_one) == _situations(together)
    assert ('2', '05:50', 'non_codee') not in _situations(one_by_one)
