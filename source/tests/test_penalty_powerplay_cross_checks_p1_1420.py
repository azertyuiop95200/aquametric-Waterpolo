"""P1-1420 : feuilles / tableaux de totaux — penalties tirés (ou marqués) par une équipe > penalties concédés par l'adversaire,
buts en supériorité > exclusions commises par l'adversaire : signalés « à vérifier », jamais corrigés. Avant : acceptés
sans un mot (« aucune incohérence »)."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from analytics import team_sheet
from analytics.app_bridge import team_aliases
from analytics.box_score import parse_files, team_cross_checks

NAMES = {"A": "Lille", "B": "Nice"}


def _rows(text):
    rows, errors = parse_files([("f.csv", text)], aliases=team_aliases("Lille", "Nice"))
    assert not errors, errors
    return rows


def test_box_score_penalties_and_power_play_flagged():
    sheet = ("Équipe,Bonnet,Buts,Tirs,Buts sup.,Tirs sup.,Penalties tirés,Buts pen.,Exclusions,Penalties concédés\n"
             "Lille,3,3,6,2,3,2,1,0,0\nLille,5,1,3,1,1,1,1,1,0\n"
             "Nice,4,1,5,0,1,0,0,1,1\nNice,7,1,4,0,0,0,0,1,0\n")
    msgs = team_cross_checks(_rows(sheet), NAMES)
    assert any(m.startswith("Lille : 3 penalties tirés pour 1 penalty concédé par Nice") and "à vérifier" in m for m in msgs), msgs
    assert any(m.startswith("Lille : 3 buts en supériorité pour 2 exclusions commises par Nice") for m in msgs), msgs
    assert not any(m.startswith("Nice") for m in msgs), msgs


def test_box_score_consistent_or_incomplete_not_flagged():
    ok = ("Équipe,Bonnet,Buts,Buts sup.,Penalties tirés,Exclusions,Penalties concédés\n"
          "Lille,3,2,1,1,1,0\nLille,5,1,1,0,0,0\nNice,4,1,0,0,1,1\nNice,7,1,0,0,1,0\n")
    assert team_cross_checks(_rows(ok), NAMES) == []
    # penalties concédés / exclusions de Nice incomplets (case vide) : rien
    partial = ("Équipe,Bonnet,Buts,Buts sup.,Penalties tirés,Exclusions,Penalties concédés\n"
               "Lille,3,3,3,2,1,0\nLille,5,1,1,0,0,0\nNice,4,1,0,0,1,0\nNice,7,1,0,0,,\n")
    assert team_cross_checks(_rows(partial), NAMES) == []


def test_team_sheet_flagged_and_consistent():
    al = team_aliases("Caen", "Sète")
    bad = team_sheet.read_team_sheet(
        "indicateur;Caen;Sète\nButs;9;4\nButs en supériorité;4;1\nPenalties tirés;3;0\nExclusions commises;5;3\n"
        "Penalties concédés;0;1\n", al)
    msgs = bad["verifier"]
    assert any(m.startswith("équipe A : Penalties tirés 3 > Penalties concédés de l'équipe B 1") for m in msgs), msgs
    assert any(m.startswith("équipe A : Buts en supériorité 4 > Exclusions commises de l'équipe B 3") for m in msgs), msgs
    assert not any(m.startswith("équipe B") for m in msgs), msgs
    ok = team_sheet.read_team_sheet(
        "indicateur;Caen;Sète\nButs;9;4\nButs en supériorité;3;1\nPenalties tirés;1;0\nExclusions commises;5;3\n"
        "Penalties concédés;0;1\n", al)
    assert ok["verifier"] == [], ok["verifier"]
