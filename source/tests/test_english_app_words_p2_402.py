"""P2-402 : écritures d'applis de stats anglophones encore refusées : effectifs AVANT le type (« 6v5 Goal », « 5v6 Goal »,
« 6x5 Shot »), arrêt écrit « Goalie save » / « GK » / « Goalkeeper » (équivalents de « GB » / « gardienne », P2-396),
but sur coup franc direct en type (« Free throw goal », « Coup franc but »). Les écritures ambiguës restent refusées."""
from analytics.app_bridge import merge_csv_files

H = "periode,chrono,equipe,bonnet,type,issue,situation\n"


def _one(cells):
    csv, _rows, errs, _dup = merge_csv_files([("x.csv", (H + "1,7:00,A,5," + cells + "\n").encode())])[:4]
    body = csv.splitlines()[1:]
    return (body[0].split(",")[:7] if body else None), errs


def test_counts_before_type():
    assert _one("6v5 Goal,,")[0] == ["1", "7:00", "A", "5", "tir", "but", "superiorite"]
    assert _one("5v6 Goal,,")[0] == ["1", "7:00", "A", "5", "tir", "but", "inferiorite"]
    assert _one("6x5 Shot,saved,")[0] == ["1", "7:00", "A", "5", "tir", "arret", "superiorite"]
    assert _one("6 on 5 goal,,")[0] == ["1", "7:00", "A", "5", "tir", "but", "superiorite"]


def test_counts_before_type_contradiction_still_refused():
    row, errs = _one("6v5 Goal,,5v6")
    assert row is None and errs


def test_goalie_save_issue_and_type():
    for issue in ("Goalie save", "Goalie", "GK", "Goalkeeper", "Keeper"):
        assert _one("Shot," + issue + ",")[0][5] == "arret", issue
    row, errs = _one("Goalie save,,")
    assert not errs
    assert row[2] == "B" and row[3] == "" and row[4:6] == ["tir", "arret"]  # tir arrêté de l'AUTRE équipe (P2-94)


def test_free_throw_goal_types():
    for t in ("Free throw goal", "Coup franc but", "But sur coup franc"):
        assert _one(t + ",,")[0] == ["1", "7:00", "A", "5", "tir", "but", "coup_franc"], t


def test_ambiguous_still_refused():
    assert _one("Tir,but,7v6")[0] is None  # gardienne sortie ou comptée ? jamais deviné
    assert _one("Tir,sauvé,")[0] is None   # décision P2-118 inchangée


def test_us_ejection_block_attempt_and_five_meter_words():
    row, errs = _one("Drawn ejection,,")
    assert not errs and row[2] == "B" and row[3] == "" and row[4] == "exclusion"  # faute de l'AUTRE équipe (P2-91)
    assert _one("Earned ejection,,")[0][4] == "exclusion"
    assert _one("Field block,,")[0][4] == "contre"
    assert _one("Shot attempt,goal,")[0][4:6] == ["tir", "but"]
    assert _one("5 meter,goal,")[0][4:7] == ["tir", "but", "penalty"]
    assert _one("Attempt,goal,")[0] is None  # tir ou passe ? refus conservé


def _full(cells):
    csv = merge_csv_files([("x.csv", (H + "1,7:00,A,5," + cells + "\n").encode())])[0]
    body = csv.splitlines()[1:]
    return body[0].split(",") if body else None


def test_goal_qualified_like_known_shot_types():
    row = _full("But de loin,,")
    assert row[4:6] == ["tir", "but"] and "extérieur" in row
    assert "2 m" in _full("But à 2 m,,")
    assert _one("Lob goal,,")[0][4:6] == ["tir", "but"] and "lob" in _full("Lob goal,,")
    assert "aile" in _full("Wing goal,,")
    assert _one("But en jeu placé,,")[0][4:7] == ["tir", "but", "jeu_place"]
    assert _one("But en lob,arrêt,")[0] is None  # but ou arrêt ? contradiction refusée


def test_ca_in_situation_column():
    assert _one("Tir,but,CA")[0][4:7] == ["tir", "but", "contre_attaque"]
    assert _one("Tir,arrêt,C.A.")[0][4:7] == ["tir", "arret", "contre_attaque"]
    assert _one("Tir,but,contre")[0] is None  # contre-attaque ou tir contré ? refus conservé
