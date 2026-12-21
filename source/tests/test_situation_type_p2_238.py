"""P2-238 / P2-239 : situation seule codée comme type (« Contre-attaque » + « But », « Supériorité » + « Arrêté »,
« Tir à 5 m ») : avant « type inconnu ». Lue comme un tir dans cette situation SEULEMENT si l'issue est une issue de tir ;
sinon rejetée avec la raison. « Récupération » / « Ballon récupéré » : refus motivé (interception ou rebond ?)."""
import os

from analytics.app_bridge import merge_csv_files
from analytics.events import load_events

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

H = "periode;chrono;equipe;joueur;type;issue;situation\n"


def _merge(rows):
    merged, _, errors, _ = merge_csv_files([("x.csv", (H + rows).encode())])
    return load_events(merged)[0], errors


def test_situation_word_with_shot_issue_is_a_shot_in_that_situation():
    events, errors = _merge("1;07:30;A;7;Contre-attaque;But;\n1;07:00;B;5;Supériorité;Arrêté;\n"
                            "2;06:00;A;3;Man down;Goal;\n2;05:00;B;9;Tir à 5 m;Hors cadre;\n"
                            "3;04:00;A;4;6c5;Poteau;superiorite\n")
    assert not errors, errors
    got = [(e["equipe"], e["joueur"], e["type"], e["issue"], e["situation"]) for e in events]
    assert got == [("A", "7", "tir", "but", "contre_attaque"), ("B", "5", "tir", "arret", "superiorite"),
                   ("A", "3", "tir", "but", "inferiorite"), ("B", "9", "tir", "hors_cadre", "penalty"),
                   ("A", "4", "tir", "poteau", "superiorite")]


def test_situation_word_without_shot_issue_is_rejected_with_reason():
    events, errors = _merge("1;07:30;A;7;Contre-attaque;;\n1;07:00;B;5;Supériorité;Perte;\n"
                            "1;06:00;A;7;Contre-attaque;But;superiorite\n")
    assert events == []
    assert len(errors) == 3
    assert "situation de jeu sans action" in errors[0] and "situation de jeu sans action" in errors[1]
    assert "contredit la situation" in errors[2]


def test_recovered_ball_is_refused_with_reason_p2_239():
    events, errors = _merge("1;07:30;A;7;Récupération;;\n1;07:00;B;5;Ballon récupéré;;\n1;06:00;A;2;Interception;;\n")
    assert [e["type"] for e in events] == ["interception"]
    assert len(errors) == 2 and all("interception (ballon pris à l'adversaire) ou rebond" in e for e in errors)
    assert not any("type inconnu" in e for e in errors)


def test_qualified_shot_issue_p2_240():
    """« Réussi » sur un tir = but ; « Raté (arrêt) » / « Raté - hors cadre » / « Manqué : poteau » = l'issue précisée.
    « Raté » seul reste ambigu (P2-130) ; « Réussi » sur une passe reste « réussie »."""
    events, errors = _merge("1;07:45;A;7;Tir;Réussi;\n1;07:30;A;7;Tir;Raté (arrêt);\n1;07:20;B;4;Tir;Raté - hors cadre;\n"
                            "1;07:10;B;4;Penalty;Manqué : poteau;\n1;07:00;A;2;Passe;Réussi;\n1;06:50;A;7;Tir;Raté;\n"
                            "1;06:40;A;7;Tir;Raté (but);\n")
    got = [(e["type"], e["issue"]) for e in events]
    assert got == [("tir", "but"), ("tir", "arret"), ("tir", "hors_cadre"), ("tir", "poteau"), ("passe", "reussie")]
    assert events[3]["situation"] == "penalty"
    assert len(errors) == 2 and "ambiguë" in errors[0] and "rate_(but)" in errors[1]
