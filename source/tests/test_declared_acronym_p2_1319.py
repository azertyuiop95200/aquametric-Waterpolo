"""P2-1319 : match saisi avec des noms COURTS (« Lille – Granville ») et fichier écrit avec les sigles des clubs (« LUC », « GWP ») :
refusé avec explication (P2-1311 / P2-1318). La pré-lecture demande désormais l'équipe de chaque sigle (``sigle_a_preciser``) et
l'import lit les sigles DÉCLARÉS (``sigles_fichiers`` = « LUC=A ») — jamais devinés, jamais lus en minuscules (joueuse « Luc »)."""
import os
import re
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics.app_bridge import (import_questions, merge_csv_files, parse_declared_acronyms, team_acronym,
                                  team_aliases, with_declared_acronyms)

SHORT = team_aliases('Lille', 'Granville')
COLUMNS = 'periode;chrono;LUC;GWP;action;resultat\n1;7:30;7;;tir;but\n1;6:00;;4;tir;but\n2;5:00;9;;tir;but\n'
TEAM_COL = 'periode;chrono;equipe;bonnet;action\n1;7:30;LUC;7;but\n1;6:00;GWP;4;but\n1;5:00;Luc;4;but\n'


def test_parse_declared_acronyms():
    assert parse_declared_acronyms(['LUC=A', 'G.W.P.=b', '', 'CNM=', 'sans_egal']) == {'luc': 'A', 'gwp': 'B'}
    assert parse_declared_acronyms(None) == {} and parse_declared_acronyms('LUC=A') == {}
    for bad in (['LUC=C'], ['luc=A'], ['LUC=A', 'LUC=B'], ['TROPLONG=A']):
        with pytest.raises(ValueError):
            parse_declared_acronyms(bad)


def test_declared_acronym_read_only_in_capitals():
    aliases = with_declared_acronyms(SHORT, {'luc': 'A', 'gwp': 'B'})
    assert team_acronym('LUC', aliases) == 'A' and team_acronym('L.U.C.', aliases) == 'A'
    assert team_acronym('GWP', aliases) == 'B'
    assert team_acronym('Luc', aliases) is None and team_acronym('LUC', SHORT) is None
    assert with_declared_acronyms(SHORT, {}) is SHORT


def test_questions_list_refused_acronyms():
    assert import_questions([('m.csv', COLUMNS.encode())], SHORT, check_team=True, acronyms=True)['sigle'] == ['LUC', 'GWP']
    assert import_questions([('j.csv', TEAM_COL.encode())], SHORT, check_team=True, acronyms=True)['sigle'] == ['LUC', 'GWP']
    # noms d'équipe inconnus : jamais demandé ; sans ``acronyms`` : forme de réponse inchangée
    assert import_questions([('m.csv', COLUMNS.encode())], None, acronyms=True)['sigle'] == []
    assert 'sigle' not in import_questions([('m.csv', COLUMNS.encode())], SHORT, check_team=True)
    declared = with_declared_acronyms(SHORT, {'luc': 'A', 'gwp': 'B'})
    assert import_questions([('m.csv', COLUMNS.encode())], declared, check_team=True, acronyms=True)['sigle'] == []


def test_merge_with_declared_acronyms():
    aliases = with_declared_acronyms(SHORT, parse_declared_acronyms(['LUC=A', 'GWP=B']))
    _, rows, errors, _ = merge_csv_files([('m.csv', COLUMNS.encode())], aliases=aliases)
    assert not errors, errors
    assert sorted((r['equipe'], r['joueur']) for r in rows) == [('A', '7'), ('A', '9'), ('B', '4')]
    _, rows, errors, _ = merge_csv_files([('j.csv', TEAM_COL.encode())], aliases=aliases)
    assert sorted((r['equipe'], r['joueur']) for r in rows) == [('A', '7'), ('B', '4')]
    assert len(errors) == 1 and '« Luc »' in errors[0]  # minuscules : jamais lu comme le sigle
    _, rows, errors, _ = merge_csv_files([('m.csv', COLUMNS.encode())], aliases=SHORT)
    assert not rows and "déclarer à l'import" in errors[0]


def _client():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p21319-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    return client


def test_preview_then_import_with_declared_acronyms():
    client = _client()
    team = f"Lille {uuid.uuid4().hex[:6]}"
    files = [("files", ("match.csv", COLUMNS.encode(), "text/csv"))]
    pre = client.post("/stats/import/preview", files=files, data={"team_name": team, "opponent": "Granville"}).json()
    assert pre["sigle_a_preciser"] == ["LUC", "GWP"], pre
    pre = client.post("/stats/import/preview", files=files, data={
        "team_name": team, "opponent": "Granville", "sigles_fichiers": ["LUC=A", "GWP=B"]}).json()
    assert pre.get("sigle_a_preciser", []) == [], pre
    refused = client.post("/stats/import/new", files=files, data={
        "team_name": team, "category": "Women", "opponent": "Granville"}, follow_redirects=False)
    assert refused.status_code == 400, refused.text
    r = client.post("/stats/import/new", files=files, data={
        "team_name": team, "category": "Women", "opponent": "Granville", "sigles_fichiers": ["LUC=A", "GWP=B"]},
        follow_redirects=False)
    assert r.status_code == 303, r.text
    mid = int(r.headers["location"].split("/")[2])
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", client.get(f"/matches/{mid}/analysis/result").text))
    assert "2 – 1" in text, text[:2000]


def test_bad_declared_acronym_refused_before_creating():
    client = _client()
    r = client.post("/stats/import/new", files=[("files", ("match.csv", COLUMNS.encode(), "text/csv"))], data={
        "team_name": "Lille x", "category": "Women", "opponent": "Granville", "sigles_fichiers": ["LUC=Z"]},
        follow_redirects=False)
    assert r.status_code == 400


def test_form_script_offers_acronym_choice():
    with open(os.path.join(os.path.dirname(__file__), "..", "static", "stats-swap-files.js"), encoding="utf-8") as fh:
        js = fh.read()
    assert "sigle_a_preciser" in js and "name = 'sigles_fichiers'" in js and "data.append('sigles_fichiers'" in js
