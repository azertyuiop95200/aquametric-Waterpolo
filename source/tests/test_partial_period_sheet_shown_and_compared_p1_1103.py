"""P1-1103 : feuille par joueuse (ou tableau d'équipes) d'une partie du match, périodes ajoutées une par une dans le désordre :
(a) la note disait « totaux affichés : ceux de Q1.csv » alors que la feuille enregistrée est la 1re importée (« Q3.csv ») ;
(b) la feuille d'un quart était comparée à TOUT le codage (« 1 but sur la feuille, 2 dans le codage ») et « la feuille couvre le match
entier » — contraire à la note. Elle est maintenant comparée aux seules actions codées de sa période."""
import os
import re

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import test_period_player_sheets_added_one_by_one_p1_1090 as base
import test_team_period_sheets_added_one_by_one_p1_1091 as team

ACT = b"periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n1,6:30,B,4,tir,rate\n2,6:00,A,5,tir,but\n2,5:00,B,4,tir,but\n"


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("&#x27;", "'")


def test_note_names_the_first_imported_quarter():
    client = base._client()
    mid = base._new(client)
    base._import(client, mid, [("Q3.csv", base.Q[3])], "remplacer")
    base._import(client, mid, [("Q1.csv", base.Q[1])], "ajouter")
    out = base._import(client, mid, [("Q4.csv", base.Q[4])], "ajouter")
    assert any("reste « Q3.csv »" in w for w in out["points_a_verifier_feuille"]), out
    page = _text(client.get(f"/matches/{mid}/statistiques").text)
    assert "ceux de « Q3.csv »" in page and "ceux de « Q1.csv »" not in page


def test_quarter_sheet_compared_to_its_quarter_only():
    client = base._client()
    mid = base._new(client)
    r = client.post(f"/matches/{mid}/codage/import", data={"mode": "remplacer"}, headers={"accept": "application/json"},
                    files=[("files", ("actions.csv", ACT, "text/csv")), ("files", ("Q1.csv", base.Q[1].encode(), "text/csv"))])
    assert r.status_code == 200, r.text[:300]
    page = _text(client.get(f"/matches/{mid}/statistiques").text)
    assert "une partie du match seulement" in page
    assert "seules actions codées en P1" in page
    assert "couvre le match entier" not in page
    assert "1 but sur la feuille importée, 2 dans le codage" not in page  # Granville : 1 but en P1 sur la feuille comme codé
    # toutes les périodes ajoutées : comparaison au match entier de nouveau
    for q in (2, 3, 4):
        base._import(client, mid, [(f"Q{q}.csv", base.Q[q])], "ajouter")
    page = _text(client.get(f"/matches/{mid}/statistiques").text)
    assert "seules actions codées" not in page and "une partie du match seulement" not in page


def test_team_tables_note_names_the_first_imported_quarter():
    client = team._client()
    mid = team._new(client, [("Q3.csv", team.P[3])])
    for q in (1, 4):
        r = team._add(client, mid, [(f"Q{q}.csv", team.P[q])])
        assert r.status_code == 200, r.text[:300]
    notes = team._sheet(mid).get("verifier") or []
    assert any("« Q3.csv », lu comme le match entier" in v for v in notes), notes
