"""P1-1449 : la feuille publique (bibliothèque FFN) n'est associée à un match que si elle le désigne sans ambiguïté.

Avant : un match « Lille – Nice » quelconque (sans date, codé 1 – 1) affichait dans le rapport « Statistiques de la feuille
publique associée » = Lille 20 – 11 Nice, alors que la bibliothèque contient l'aller ET le retour."""
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

from services import analysis_product as ap


class _DB:
    def __init__(self, items):
        self.items = items

    def scalars(self, _query):
        return SimpleNamespace(all=lambda: list(self.items))


def _item(i, a, b, season="2025-2026", competition="Elite Féminine"):
    return SimpleNamespace(id=i, team_a=a, team_b=b, season=season, competition=competition)


def _match(team, opponent, date="", competition=""):
    return SimpleNamespace(team=SimpleNamespace(name=team), opponent=opponent, match_date=date, competition=competition)


LILLE, NICE = "Lille UC Métropole Water-Polo", "Olympic Nice Natation"


def test_home_and_away_sheets_are_ambiguous_without_more_information():
    db = _DB([_item(7, LILLE, NICE), _item(1, NICE, LILLE)])
    assert ap._public_reference(db, _match("Lille", "Nice")) is None
    assert ap._public_reference(db, _match("Lille", "Nice", date="2026-03-14")) is None


def test_season_of_the_match_date_is_required():
    db = _DB([_item(7, LILLE, NICE, season="2025-2026"), _item(30, LILLE, NICE, season="2024-2025")])
    assert ap._public_reference(db, _match("Lille", "Nice", date="14/03/2026")).id == 7
    assert ap._public_reference(db, _match("Lille", "Nice", date="2024-11-02")).id == 30
    assert ap._public_reference(db, _match("Lille", "Nice", date="2026-10-03")) is None  # saison 2026-2027 : absente
    assert ap._public_reference(db, _match("Lille", "Nice")) is None  # sans date : deux saisons possibles


def test_single_unambiguous_sheet_is_still_associated():
    db = _DB([_item(7, LILLE, NICE), _item(13, "Granville Water Polo", "Laval Water Polo", competition="Nationale 1 Féminine")])
    assert ap._public_reference(db, _match("Lille", "Nice")).id == 7
    assert ap._public_reference(db, _match("Granville", "Laval")).id == 13
    assert ap._public_reference(db, _match("Granville", "Nice")) is None
    # Concours exact : la compétition départage deux feuilles.
    db = _DB([_item(7, LILLE, NICE, competition="Elite Féminine"), _item(8, LILLE, NICE, competition="Coupe de France")])
    assert ap._public_reference(db, _match("Lille", "Nice", competition="Coupe de France")).id == 8


def test_match_season():
    assert ap._match_season("2025-09-01") == "2025-2026"
    assert ap._match_season("31/07/2026") == "2025-2026"
    assert ap._match_season("") == "" and ap._match_season("samedi") == ""


def test_reference_keys_are_labelled_in_french():
    from services.measurement_report import LABELS
    for key in ("team_a", "score_a", "official_source_url", "tactical_summary", "players", "association"):
        assert key in LABELS and "_" not in LABELS[key]
    assert LABELS["valeur:source_quality:federation_official"] == "Fédération (officiel)"


def test_dated_sheets_are_matched_by_the_match_day():
    import json

    def dated(i, a, b, day):
        item = _item(i, a, b, competition="Nationale 1 Féminine")
        item.team_stats_json = json.dumps({"_aquametric": {"match_date": day}})
        return item
    db = _DB([dated(20, "Granville Water Polo", "AS Montgeron Water Polo", "2026-03-14"),
              dated(14, "AS Montgeron Water Polo", "Granville Water Polo", "2025-11-08")])
    assert ap._public_reference(db, _match("Granville", "Montgeron", date="14/03/2026")).id == 20
    assert ap._public_reference(db, _match("Granville", "Montgeron", date="2025-11-08")).id == 14
    assert ap._public_reference(db, _match("Granville", "Montgeron", date="2025-11-09")) is None
    assert ap._public_reference(db, _match("Granville", "Montgeron")) is None
