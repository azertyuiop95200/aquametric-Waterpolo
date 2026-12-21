"""P2-241 : en-têtes abrégés de feuilles (« Eq », « Res ») et « Side » pour l'équipe : avant, fichier refusé
(« colonnes obligatoires absentes : equipe ») ou issue perdue. « Side » ne remplace jamais une vraie colonne « Team »."""
import os

from analytics.app_bridge import merge_csv_files
from analytics.events import load_events

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _merge(text):
    conflicts = []
    merged, _, errors, _ = merge_csv_files([("x.csv", text.encode())], conflicts=conflicts)
    return load_events(merged)[0], errors, conflicts


def test_abbreviated_headers_are_read():
    events, errors, conflicts = _merge("QT;Chrono;Eq;N°;Action;Res\n1;7:45;A;7;Tir;But\n2;6:00;B;5;Tir;Arrêté\n")
    assert not errors and not conflicts, (errors, conflicts)
    assert [(e["equipe"], e["joueur"], e["issue"]) for e in events] == [("A", "7", "but"), ("B", "5", "arret")]
    events, errors, conflicts = _merge("Per,Clock,Side,No,Action,Res\n1,7:45,B,7,Shot,Goal\n")
    assert not errors and [(e["equipe"], e["issue"]) for e in events] == [("B", "but")]


def test_side_never_replaces_a_real_team_column():
    events, errors, conflicts = _merge("Side,Period,Clock,Team,Cap,Action,Result\nLeft,1,7:45,A,7,Shot,Goal\n")
    assert not errors and [e["equipe"] for e in events] == ["A"]
    assert any("Side" in c and "non lues" in c for c in conflicts)
