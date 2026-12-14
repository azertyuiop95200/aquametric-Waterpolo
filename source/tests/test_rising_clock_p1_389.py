"""P1-389 : colonne chrono qui augmente dans chaque période (temps écoulé nommé « chrono ») signalée à l'import."""
from analytics.app_bridge import merge_csv_files

HEADER = 'periode,chrono,equipe,joueur,type,issue\n'


def _rows(clocks_by_period):
    lines = []
    for period, clocks in clocks_by_period:
        for i, clock in enumerate(clocks):
            lines.append(f"{period},{clock},{'AB'[i % 2]},{i % 6 + 2},tir,{'but' if i % 3 == 0 else 'arret'}")
    return HEADER + '\n'.join(lines) + '\n'


def _warnings(text, name='match.csv'):
    conflicts = []
    merge_csv_files([(name, text.encode())], conflicts=conflicts)
    return [c for c in conflicts if 'AUGMENTENT' in c]


def test_elapsed_clock_named_chrono_is_flagged():
    text = _rows([(1, ['0:30', '1:45', '3:10', '5:02', '7:40']), (2, ['0:20', '2:00', '4:15', '6:30'])])
    found = _warnings(text)
    assert len(found) == 1
    assert 'match.csv' in found[0] and 'P1, P2' in found[0] and 'temps_ecoule' in found[0]
    assert 'rien n\'a été converti' in found[0]


def test_remaining_clock_is_not_flagged():
    text = _rows([(1, ['7:40', '5:02', '3:10', '1:45', '0:30']), (2, ['6:30', '4:15', '2:00', '0:20'])])
    assert _warnings(text) == []


def test_file_not_in_match_order_is_not_flagged():
    # Trié par période DÉCROISSANTE : l'ordre des lignes ne dit rien du sens du temps.
    text = _rows([(2, ['0:20', '2:00', '4:15', '6:30']), (1, ['0:30', '1:45', '3:10', '5:02', '7:40'])])
    assert _warnings(text) == []


def test_mixed_order_is_not_flagged():
    text = _rows([(1, ['7:40', '1:45', '5:02', '0:30', '3:10', '6:00', '2:00'])])
    assert _warnings(text) == []


def test_too_few_lines_is_not_flagged():
    text = _rows([(1, ['0:30', '1:45', '3:10'])])
    assert _warnings(text) == []


def test_video_going_backwards_cancels_warning():
    text = ('periode,chrono,equipe,joueur,type,issue,video_s\n'
            + '\n'.join(f"1,{c},A,{i + 2},tir,arret,{900 - i * 60}" for i, c in
                        enumerate(['0:30', '1:00', '1:45', '3:10', '5:02', '6:00', '7:40'])) + '\n')
    assert _warnings(text) == []


def test_video_going_forward_is_cited_as_proof():
    text = ('periode,chrono,equipe,joueur,type,issue,video_s\n'
            + '\n'.join(f"1,{c},A,{i + 2},tir,arret,{100 + i * 60}" for i, c in
                        enumerate(['0:30', '1:00', '1:45', '3:10', '5:02', '6:00', '7:40'])) + '\n')
    found = _warnings(text)
    assert len(found) == 1 and 'instants vidéo avancent' in found[0]


def test_true_elapsed_column_is_not_flagged():
    text = _rows([(1, ['0:30', '1:45', '3:10', '5:02', '7:40']), (2, ['0:20', '2:00', '4:15', '6:30'])])
    text = text.replace('periode,chrono,', 'periode,temps_ecoule,', 1)
    assert _warnings(text) == []


def test_warning_shown_after_import_from_new_analysis():
    import os
    import uuid
    os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")
    from fastapi.testclient import TestClient
    from main import app

    client = TestClient(app)
    r = client.post("/register", data={"name": "Chrono", "email": f"chrono-{uuid.uuid4().hex[:10]}@example.com",
                                       "password": "password123"}, follow_redirects=False)
    assert r.status_code == 303
    text = _rows([(1, ['0:30', '1:45', '3:10', '5:02', '7:40']), (2, ['0:20', '2:00', '4:15', '6:30'])])
    r = client.post("/stats/import/new", data={"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "opponent": "Adv"},
                    files={"files": ("montant.csv", text.encode(), "text/csv")}, follow_redirects=False)
    assert r.status_code == 303, r.text
    page = client.get(r.headers["location"]).text
    assert "les chronos AUGMENTENT" in page


def test_remaining_clock_named_elapsed_is_flagged():
    text = _rows([(1, ['7:40', '5:02', '3:10', '1:45', '0:30']), (2, ['6:30', '4:15', '2:00', '0:20'])])
    text = text.replace('periode,chrono,', 'periode,temps_ecoule,', 1)
    conflicts = []
    merge_csv_files([('ecoule.csv', text.encode())], conflicts=conflicts)
    found = [c for c in conflicts if 'DIMINUENT' in c]
    assert len(found) == 1 and 'ecoule.csv' in found[0] and '« chrono »' in found[0]
    assert not [c for c in conflicts if 'AUGMENTENT' in c]
