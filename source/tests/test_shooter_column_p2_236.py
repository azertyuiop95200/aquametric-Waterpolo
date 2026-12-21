"""P2-236 : colonne « Shooter » / « Tireuse » / « Scorer » d'un export de tirs : avant, « colonne non lue » et la
tireuse de chaque tir perdue. Seule : elle identifie la joueuse ; à côté d'une colonne bonnet : c'est son nom."""
import os

from analytics.app_bridge import merge_csv_files
from analytics.events import load_events

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _one(text):
    conflicts = []
    merged, _, errors, _ = merge_csv_files([("x.csv", text)], conflicts=conflicts)
    assert not errors, errors
    assert not any("non lues" in c for c in conflicts), conflicts
    return load_events(merged)[0][0]


def test_shooter_column_alone_identifies_player():
    e = _one("Period,Clock,Team,Shooter,Event,Shot result,Goalie\n1,7:00,A,7 Martin,Shot,Saved,1 Roux\n")
    assert (e["joueur"], e["nom"], e["gardienne"], e["nom_gardienne"]) == ("7", "Martin", "1", "Roux")
    e = _one("periode,chrono,equipe,tireuse,type,issue\n1,7:00,B,5,tir,but\n")
    assert e["joueur"] == "5"


def test_shooter_column_next_to_cap_is_the_name():
    e = _one("Period,Clock,Team,Cap,Shooter,Event,Result\n1,7:00,A,7,Martin,Shot,Goal\n")
    assert (e["joueur"], e["nom"]) == ("7", "Martin")
