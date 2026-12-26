"""P1-1419 : tableau de totaux par équipe — contrôles croisés entre équipes (arrêts + buts adverses > tirs adverses, passes
décisives > buts, exclusions provoquées > commises adverses, penalties obtenus > concédés adverses, sprints > 4) dits
« à vérifier », jamais corrigés. Avant : aucun de ces points n'était signalé."""
from analytics import team_sheet
from analytics.app_bridge import team_aliases

AL = team_aliases("Caen", "Sète")


def test_impossible_cross_totals_flagged():
    sheet = team_sheet.read_team_sheet(
        "indicateur;Caen;Sète\nButs;9;4\nTirs;20;11\nArrêts;9;6\nPasses décisives;10;2\nExclusions commises;5;4\n"
        "Exclusions provoquées;6;5\nPenalties obtenus;2;0\nPenalties concédés;0;1\nSprints gagnés;3;2\n", AL)
    msgs = sheet["verifier"]
    assert any(m.startswith("équipe A : 9 arrêts + 4 buts adverses = 13 tirs subis, plus que les 11 tirs") for m in msgs), msgs
    assert any(m.startswith("équipe A : 10 passes décisives pour 9 buts") for m in msgs), msgs
    assert any(m.startswith("équipe A : Exclusions provoquées 6 > Exclusions commises de l'équipe B 4") for m in msgs), msgs
    assert any(m.startswith("équipe A : Penalties obtenus 2 > Penalties concédés de l'équipe B 1") for m in msgs), msgs
    assert any(m.startswith("5 sprints gagnés au total") for m in msgs), msgs
    # Sète : 6 arrêts + 9 buts = 15 ≤ 20 tirs ; 2 passes pour 4 buts ; 5 provoquées pour 5 commises : rien
    assert not any(m.startswith("équipe B") for m in msgs), msgs


def test_consistent_sheet_not_flagged():
    sheet = team_sheet.read_team_sheet(
        "indicateur;Caen;Sète\nButs;9;4\nTirs;20;14\nArrêts;9;6\nPasses décisives;5;2\nExclusions commises;5;6\n"
        "Exclusions provoquées;6;5\nSprints gagnés;3;1\n", AL)
    assert sheet["verifier"] == []
