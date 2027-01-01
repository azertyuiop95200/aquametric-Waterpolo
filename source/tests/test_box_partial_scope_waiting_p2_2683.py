"""P2-2683 (sonde 708 : `sonde_un_fichier_pause.py --feuilles q12 --xlsx classeur-equipes`) : feuilles par joueuse « Q1 » et
« Q2 » reçues, P3 / P4 absentes : « totaux de « stats.xlsx › Q1 » ; manque(nt) : P3, P4 » laissait croire P2 comptée
(« Meilleure buteuse Granville : #4 (le seul but de l'équipe) » alors que la feuille de P2 en compte un autre). Seule la
feuille affichée est comptée : les autres reçues sont dites en attente."""
import match_stats_routes as msr


def _scope(monkeypatch, sheets, shown=None):
    monkeypatch.setattr(msr, "_box_period_sheets",
                        lambda db, m: {"kind": "Q", "sheets": sheets, "shown": shown})
    return msr._box_partial_scope(None, None)


def test_other_received_sheets_said_waiting(monkeypatch):
    got = _scope(monkeypatch, {1: ("stats.xlsx › Q1", ""), 2: ("stats.xlsx › Q2", "")}, 1)
    assert got == ("la feuille par joueuse ne couvre qu'une partie du match (totaux de « stats.xlsx › Q1 » (P1) seulement ; "
                   "P2 reçue, pas encore additionnée ; manque(nt) : P3, P4)")


def test_single_sheet_unchanged(monkeypatch):
    assert _scope(monkeypatch, {1: ("Q1.csv", "")}) == (
        "la feuille par joueuse ne couvre qu'une partie du match (totaux de « Q1.csv » ; manque(nt) : P2, P3, P4)")
