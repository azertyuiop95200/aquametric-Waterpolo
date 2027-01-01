"""P2-2682 (sonde 708) : feuille par joueuse « Granville : 3 buts sur la feuille importée, 2 dans le codage. » alors que le
3ᵉ but de Granville a été rejeté au dernier import (chrono invalide) : la cause est dite quand les buts rejetés font
exactement l'écart ; sinon (écart plus grand, autre équipe, aucun rejet) la ligne reste telle quelle."""
import match_stats_routes as msr

NAMES = ("Granville", "Lille")
GAP = "Granville : 3 buts sur la feuille importée, 2 dans le codage."


def test_rejected_goal_explains_sheet_gap(monkeypatch):
    monkeypatch.setattr(msr, "_rejected_goals", lambda m, c: {"A": 1})
    assert msr._box_gaps_with_rejected([GAP, "Granville #4 : 2 buts sur la feuille, 1 dans le codage."], None, None,
                                       NAMES) == [
        "Granville : 3 buts sur la feuille importée, 2 dans le codage — 1 but de Granville rejeté à l'import, non compté "
        "(à recoder) : il explique cet écart.",
        "Granville #4 : 2 buts sur la feuille, 1 dans le codage."]


def test_unchanged_otherwise(monkeypatch):
    monkeypatch.setattr(msr, "_rejected_goals", lambda m, c: {"A": 1})
    assert msr._box_gaps_with_rejected(["Granville : 4 buts sur la feuille importée, 2 dans le codage."], None, None,
                                       NAMES) == ["Granville : 4 buts sur la feuille importée, 2 dans le codage."]
    monkeypatch.setattr(msr, "_rejected_goals", lambda m, c: {"B": 1})
    assert msr._box_gaps_with_rejected([GAP], None, None, NAMES) == [GAP]
    monkeypatch.setattr(msr, "_rejected_goals", lambda m, c: {})
    assert msr._box_gaps_with_rejected([GAP], None, None, NAMES) == [GAP]
