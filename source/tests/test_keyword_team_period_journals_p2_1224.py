"""P2-1224 : journaux d'actions SANS colonne équipe en fichiers / onglets « Nous Q1 » … « Eux Q4 » ou « A Q1 » … « B Q4 » : mêmes
statistiques que le même journal découpé par équipe (référence de P1-1070 : une équipe sans aucune situation codée y reste
« situation non codée », signalé ; équipe lue au nom, comme « Granville Q1 », P0-953 / P2-1223), et import sans question par la route."""
import os
import re
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from test_same_match_same_numbers_p1_963 import NAMES, _clock, _match, _stats, _text  # noqa: E402
from test_workbook_team_sheet_with_actions_p2_799 import _xlsx  # noqa: E402  classeur minimal sans openpyxl (absent en CI)

HEAD = ['Quart', 'Chrono', 'Bonnet', 'Action']


def _rows(rows):
    return [HEAD] + [[q, _clock(t), c, w] for q, t, _T, c, _k, w in rows]


def _csv(rows):
    return ''.join(';'.join(map(str, r)) + '\n' for r in _rows(rows))


def _layouts(rows, us, them):
    side = {'A': us, 'B': them}
    part = lambda T, q: [x for x in rows if x[0] == q and x[2] == T]
    return {
        'fichiers': [(f'{side[T]} Q{q}.csv', _csv(part(T, q))) for T in 'AB' for q in range(1, 5)],
        'onglets': [('m.xlsx', _xlsx([(f'{side[T]} Q{q}', _rows(part(T, q))) for T in 'AB' for q in range(1, 5)]))],
    }


@pytest.mark.parametrize('us,them', [('Nous', 'Eux'), ('A', 'B'), ('Nous', 'Adversaire')])
@pytest.mark.parametrize('seed', [3, 11, 17])
def test_keyword_quarter_journals_equal_full_journal(seed, us, them):
    rows = _match(seed)
    want = _stats([(f'{NAMES[T]}.csv', _text([x for x in rows if x[2] == T])) for T in 'AB'])
    for name, files in _layouts(rows, us, them).items():
        assert _stats(files) == want, name


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21224-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def test_route_imports_keyword_quarter_journal_tabs_without_question():
    rows = [(1, 400, 'A', '5', 'but', 'But'), (1, 300, 'B', '4', 'but', 'But'), (2, 350, 'A', '6', 'but', 'But CA'),
            (3, 200, 'A', '5', 'tir', 'Tir arrêté'), (4, 100, 'B', '7', 'but', 'But')]
    for name, files in _layouts(rows, 'Nous', 'Eux').items():
        up = [("files", (n, raw if isinstance(raw, bytes) else raw.encode(), "application/octet-stream")) for n, raw in files]
        client = _client()
        team = f"Caen {uuid.uuid4().hex[:6]}"
        pre = client.post("/stats/import/preview", files=up, data={"team_name": team, "opponent": "Sète"}).json()
        assert pre["equipe_a_preciser"] == [] and pre["periode_a_preciser"] == [], (name, pre)
        r = client.post("/stats/import/new", files=up, data={"team_name": team, "category": "Women", "opponent": "Sète"},
                        follow_redirects=False)
        assert r.status_code == 303, (name, r.text[:800])
        mid = int(r.headers["location"].split("/")[2])
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", client.get(f"/matches/{mid}/analysis/result").text))
        assert "2 – 2" in text, (name, text[:1500])
