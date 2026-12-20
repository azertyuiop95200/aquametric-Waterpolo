"""P2-491 : tableau de totaux PAR ÉQUIPE transposé (une ligne par indicateur, une colonne par équipe : export « Tableur
équipes » de l'appli, récapitulatif officiel) ou feuille « Bilan » importé comme FICHIER à côté des fichiers d'actions.
Avant : rejeté « colonnes obligatoires absentes » (compté comme erreur d'import) et son score jamais comparé au score
codé. Maintenant : jamais importé comme actions (aucune action datée déduite de totaux), seulement le contrôle du score
(écart dit « à vérifier », score identique : aucun message). Seul, il reste refusé avec l'explication de P2-490."""
import os
import uuid

from analytics.app_bridge import merge_csv_files, team_aliases, team_goal_sheet

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

ACTIONS = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,4,tir,but\n1,6:00,B,5,tir,arret\n2,5:00,A,7,tir,but\n"


def test_transposed_sheet_reads_goals_and_periods_only():
    aliases = team_aliases("Granville", "Lille")
    assert team_goal_sheet("Statistique,Granville,Lille\nButs,2,0\nTirs,4,2\nExclusions obtenues,3,1\n",
                           aliases) == {"A": 2, "B": 0}
    # Colonnes d'équipe dans l'autre ordre : rattachées par leur nom, jamais par leur place.
    assert team_goal_sheet("Indicateur;Lille;Granville\nButs;0;2\n", aliases) == {"A": 2, "B": 0}
    assert team_goal_sheet("indicateur,A,B\nQ1,1,0\nQ2,1,0\nButs,2,0\n") == {
        "A": 2, "B": 0, "periodes": {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 0}}}


def test_transposed_sheet_never_guessed():
    aliases = team_aliases("Granville", "Lille")
    assert team_goal_sheet("Statistique,Lyon,Lille\nButs,2,0\n", aliases) is None  # équipe inconnue
    assert team_goal_sheet("Statistique,A,B\nTirs,4,2\n") is None  # pas de ligne des buts
    assert team_goal_sheet("Statistique,A,B\nButs,,0\n") is None  # buts non mesurés pour A
    assert team_goal_sheet("Statistique,A,B\nButs,2,0\nGoals,3,0\n") is None  # deux lignes de buts
    assert team_goal_sheet("Joueuse,A,B\nButs,2,0\n") is None  # pas un tableau d'indicateurs


def test_separate_team_file_controls_score_without_rejection():
    for sheet in ("Indicateur,A,B\nButs,2,0\nTirs,2,1\n", "Equipe,Buts\nA,2\nB,0\n"):
        conflicts = []
        _, parsed, errors, _ = merge_csv_files([("m.csv", ACTIONS), ("bilan.csv", sheet)], conflicts=conflicts)
        assert len(parsed) == 3 and not errors, errors  # avant : « bilan.csv : colonnes obligatoires absentes »
        assert not [c for c in conflicts if "bilan.csv" in c]
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("m.csv", ACTIONS), ("bilan.csv", "Indicateur,A,B\nButs,3,0\nQ2,2,0\n")],
                                           conflicts=conflicts)
    gap = [c for c in conflicts if "bilan.csv" in c]
    assert not errors and len(gap) == 1
    assert "A 3 – 0 B" in gap[0] and "buts codés A 2 – 0 B" in gap[0] and "P2" in gap[0] and "à vérifier" in gap[0]
    assert sum(1 for e in parsed if e["issue"] == "but") == 2  # rien n'est corrigé ni ajouté


def test_team_sheet_alone_still_refused():
    _, parsed, errors, _ = merge_csv_files([("bilan.csv", "Indicateur,A,B\nButs,2,0\n")])
    assert not parsed and len(errors) == 1 and "tableau de totaux par équipe" in errors[0]


def test_app_team_export_reimported_next_to_actions():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2491-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    data = {"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"}
    r = client.post("/stats/import/new", files=[("files", ("m.csv", ACTIONS.encode(), "text/csv"))], data=data,
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    export = client.get(f"/matches/{match_id}/statistiques_equipes.csv")
    assert export.status_code == 200
    r = client.post("/stats/import/new", data=data, headers={"accept": "application/json"},
                    files=[("files", ("m.csv", ACTIONS.encode(), "text/csv")),
                           ("files", ("statistiques_equipes.csv", export.content, "text/csv"))])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["evenements"] == 3 and not body["erreurs"], body  # avant : export rejeté comme erreur d'import
    assert not [c for c in body["conflits"] if "statistiques_equipes" in c]


def test_import_help_mentions_team_totals_control():
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / "templates" / "analysis_result_clean_v2.html").read_text(encoding="utf-8")
    # P2-802 : aide mise à jour (depuis P2-794 le tableau est enregistré et comparé, plus seulement contrôlé)
    assert "tableau de totaux par équipe importé avec les actions est enregistré tel quel et comparé au codage" in html
    assert "sert seulement à contrôler le score codé" not in html


def test_period_team_sheet_reads_goals_by_period():
    aliases = team_aliases("Granville", "Lille")
    sheet = "equipe,periode,buts,encaisses,tirs\nGranville,1,1,0,2\nGranville,2,1,0,1\nLille,1,0,1,0\nLille,2,0,1,1\n"
    assert team_goal_sheet(sheet, aliases) == {"A": 2, "B": 0, "periodes": {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 0}}}
    assert team_goal_sheet("equipe,periode,buts\nA,1,1\n") is None  # période sans l'autre équipe
    assert team_goal_sheet("equipe,periode,buts\nA,1,1\nA,1,0\nB,1,0\n") is None  # période en double
    assert team_goal_sheet("equipe,periode,buts\nA,1,\nB,1,0\n") is None  # buts non mesurés
    assert team_goal_sheet("periode,chrono,equipe,type,buts\n1,7:00,A,tir,1\n1,6:00,B,tir,0\n") is None  # actions


def test_period_team_file_localises_gap():
    conflicts = []
    sheet = "equipe,periode,buts\nA,1,1\nA,2,0\nB,1,0\nB,2,0\n"  # but de A en P2 absent de la feuille
    _, parsed, errors, _ = merge_csv_files([("m.csv", ACTIONS), ("per.csv", sheet)], conflicts=conflicts)
    gap = [c for c in conflicts if "per.csv" in c]
    assert not errors and len(parsed) == 3 and len(gap) == 1
    assert "A 1 – 0 B" in gap[0] and "P2 : feuille A 0 – 0 B, codé A 1 – 0 B" in gap[0]


def test_app_period_export_reimported_next_to_actions():
    from fastapi.testclient import TestClient
    from main import app
    client = TestClient(app)
    client.post("/register", data={"name": "Coach", "email": f"p2491p-{uuid.uuid4().hex[:10]}@example.com",
                                   "password": "password123"})
    data = {"team_name": f"Equipe {uuid.uuid4().hex[:6]}", "category": "Women", "opponent": "B"}
    actions = ACTIONS + "2,4:00,B,5,tir,arret\n"  # chaque équipe a une action dans chaque période
    r = client.post("/stats/import/new", files=[("files", ("m.csv", actions.encode(), "text/csv"))], data=data,
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    match_id = int(r.headers["location"].split("/")[2])
    export = client.get(f"/matches/{match_id}/statistiques_periodes.csv")
    assert export.status_code == 200
    r = client.post("/stats/import/new", data=data, headers={"accept": "application/json"},
                    files=[("files", ("m.csv", actions.encode(), "text/csv")),
                           ("files", ("statistiques_periodes.csv", export.content, "text/csv"))])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["evenements"] == 4 and not body["erreurs"], (export.text, body)
    assert not [c for c in body["conflits"] if "statistiques_periodes" in c]
