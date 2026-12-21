"""P2-408 : feuille « Bilan » par équipe (Équipe | Buts) d'un classeur d'actions.

Avant : refusée « feuille ignorée — colonnes obligatoires absentes : periode, chrono, type » (comptée comme rejet), et
le score qu'elle porte n'était jamais comparé au score codé. Maintenant : jamais importée comme actions, mais un écart
avec les buts codés est signalé « à vérifier » ; un score identique ne produit aucun message."""
from analytics.app_bridge import merge_csv_files, team_aliases, team_goal_sheet

from tests.test_analytics_xlsx_sheets import HEAD, _workbook


def _book(bilan):
    return _workbook([("Q1", [HEAD, [1, "6:00", "A", 5, "tir", "but"], [1, "4:00", "B", 3, "tir", "arret"]]),
                      ("Q2", [HEAD, [2, "6:00", "A", 7, "tir", "but"], [2, "2:00", "B", 4, "tir", "but"]]),
                      ("Bilan", bilan)])


def test_matching_team_sheet_is_neither_rejected_nor_flagged():
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("match.xlsx", _book([["Equipe", "Buts"], ["A", 2], ["B", 1]]))],
                                           conflicts=conflicts)
    assert len(parsed) == 4
    assert not errors, errors  # avant : « match.xlsx › Bilan : feuille ignorée — colonnes obligatoires absentes »
    assert not [c for c in conflicts if "Bilan" in c]


def test_mismatching_team_sheet_is_flagged_with_both_scores():
    conflicts = []
    aliases = team_aliases("Granville", "Nice")
    raw = _book([["Équipe", "Buts", "Tirs"], ["Granville", 3, 9], ["Nice", 1, 5], ["Total", 4, 14]])
    _, parsed, errors, _ = merge_csv_files([("match.xlsx", raw)], conflicts=conflicts, aliases=aliases)
    assert len(parsed) == 4 and not errors
    gap = [c for c in conflicts if "Bilan" in c]
    assert len(gap) == 1 and "A 3 – 1 B" in gap[0] and "buts codés A 2 – 1 B" in gap[0] and "équipe A" in gap[0]
    # Rien n'est corrigé : le score codé reste celui des actions.
    assert sum(1 for e in parsed if e['issue'] == 'but' and e['equipe'] == 'A') == 2


def test_unrecognised_or_action_like_sheets_are_not_team_sheets():
    assert team_goal_sheet("Equipe,Buts\nLyon,3\nNice,1\n", team_aliases("Granville", "Nice")) is None  # Lyon inconnue
    assert team_goal_sheet("Equipe,Buts\nA,3\n") is None  # une seule équipe
    assert team_goal_sheet("Equipe,Joueuse,Buts\nA,Martin,3\nB,Durand,1\n") is None  # feuille par joueuse
    assert team_goal_sheet("Equipe,Buts\nA,trois\nB,1\n") is None  # buts illisibles
    assert team_goal_sheet("Equipe;Buts\nA;3\nB;1\n") == {"A": 3, "B": 1}
    # Feuille annexe quelconque : toujours dite « feuille ignorée ».
    raw = _workbook([("Q1", [HEAD, [1, "6:00", "A", 5, "tir", "but"]]), ("Infos", [["Match", "Granville - Nice"]])])
    _, _, errors, _ = merge_csv_files([("m.xlsx", raw)], conflicts=[])
    assert len(errors) == 1 and "feuille ignorée" in errors[0]


def test_score_by_period_sheet_localises_the_gap():
    # Feuille de match « Équipe | Q1 | Q2 | Q3 | Q4 | Total » : le but manquant est situé dans sa période.
    sheet = team_goal_sheet("Equipe,Q1,Q2,Q3,Q4,Total\nA,1,1,0,0,2\nB,0,1,0,0,1\n")
    assert sheet == {"A": 2, "B": 1, "periodes": {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1},
                                                  3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}}
    conflicts = []
    raw = _book([["Equipe", "Q1", "Q2", "Q3", "Q4", "Total"], ["A", 1, 1, 0, 0, 2], ["B", 0, 1, 0, 0, 1]])
    merge_csv_files([("m.xlsx", raw)], conflicts=conflicts)
    assert not [c for c in conflicts if "Bilan" in c]  # même score, même répartition
    conflicts = []
    raw = _book([["Equipe", "Q1", "Q2", "Q3", "Q4"], ["A", 2, 0, 0, 0], ["B", 0, 1, 0, 0]])  # total déduit = 2 – 1
    merge_csv_files([("m.xlsx", raw)], conflicts=conflicts)
    gap = [c for c in conflicts if "Bilan" in c]
    assert len(gap) == 1 and "même score final" in gap[0], gap
    assert "P1 : feuille A 2 – 0 B, codé A 1 – 0 B" in gap[0] and "P2 : feuille A 0 – 1 B, codé A 1 – 1 B" in gap[0]
