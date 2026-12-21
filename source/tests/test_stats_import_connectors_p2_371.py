"""P2-371 : « Tir à 6 contre 5 » / « But en 6c5 » / « Goal in 6x5 » (connecteur entre type et effectifs) lus comme
« Tir 6c5 ». P2-372 : « Penalty » / « Tir 5m » + « Raté » = tir de penalty à l'issue ambiguë (refus avec cette raison,
jamais « concédé ou obtenu ? »)."""
from analytics import app_bridge, events

HEAD = "Période,Chrono,Équipe,Bonnet,Action,Résultat,Situation\n"


def _read(*lines):
    _, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", (HEAD + "\n".join(lines) + "\n").encode())])
    return [(r["equipe"], r["type"], r["issue"], r["situation"]) for r in rows], errors


def test_connector_between_shot_and_player_counts_is_read():
    rows, errors = _read("1,7:00,A,11,Tir à 6 contre 5,But,", "1,6:00,A,11,Tir en 6 contre 5,Arrêt,",
                         "1,5:00,A,9,But en 6c5,,", "1,4:00,B,4,Goal in 6x5,,", "1,3:00,A,2,Tir (en supériorité),But,",
                         "1,2:00,A,3,Tir à 5 contre 6,Poteau,")
    assert errors == []
    assert rows == [("A", "tir", "but", "superiorite"), ("A", "tir", "arret", "superiorite"),
                    ("A", "tir", "but", "superiorite"), ("B", "tir", "but", "superiorite"),
                    ("A", "tir", "but", "superiorite"), ("A", "tir", "poteau", "inferiorite")]
    stats = events.compute(_rows_raw("1,7:00,A,11,Tir à 6 contre 5,But,", "1,6:00,B,4,Goal in 6x5,,"))
    assert stats["equipes"]["A"]["buts"] == 1 and stats["equipes"]["B"]["buts"] == 1


def _rows_raw(*lines):
    _, rows, errors, _ = app_bridge.merge_csv_files([("f.csv", (HEAD + "\n".join(lines) + "\n").encode())])
    assert errors == []
    return rows


def test_connector_with_contradictory_situation_or_alone_is_still_rejected():
    rows, errors = _read("1,7:00,A,11,Tir à 6 contre 5,But,contre-attaque")
    assert rows == [] and errors
    rows, errors = _read("1,7:00,A,11,Tir à,But,")
    assert rows == [] and errors


def test_missed_penalty_with_ambiguous_issue_says_why():
    for line, word in (("1,7:00,A,11,Tir 5m,Raté,", "rate"), ("1,7:00,A,11,Penalty,Raté,", "rate"),
                       ("1,7:00,A,11,Penalty,Cadré,", "cadre")):
        rows, errors = _read(line)
        assert rows == [] and len(errors) == 1
        assert "tir de penalty" in errors[0] and f"« {word} » ambiguë" in errors[0]
        assert "concédé ou obtenu" not in errors[0]


def test_bare_penalty_and_known_penalty_issues_unchanged():
    rows, errors = _read("1,7:00,A,11,Penalty,,")
    assert rows == [] and "concédé ou obtenu" in errors[0]
    rows, errors = _read("1,7:00,A,11,Penalty,But,", "1,6:00,A,11,Penalty,Obtenu,")
    assert errors == []
    assert rows == [("A", "tir", "but", "penalty"), ("B", "penalty_concede", "", "jeu_place")]
