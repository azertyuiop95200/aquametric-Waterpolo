"""P1-460 : case de statistique « non relevée » écrite autrement qu'un tiret dans une feuille de totaux.

« ? », « / », « * », « none », « n.c. », « DNS », « abs. » rejetaient la LIGNE ENTIÈRE de la joueuse (« doit être un
entier ≥ 0 ») : ses buts disparaissaient des totaux de l'équipe. Maintenant case non renseignée (jamais 0), ligne gardée.
"""
import pytest

from analytics import box_score


def _parse(cell, column="exclusions"):
    text = f"equipe;joueur;nom;buts;tirs;{column}\nA;7;Dupont;2;4;{cell}\nA;8;Martin;1;3;0\n"
    return box_score.parse_files([("feuille.csv", text)])


@pytest.mark.parametrize("cell", ["?", "/", "*", "none", "None", "n.c.", "NC", "DNS", "abs.", "Absente", "inconnu",
                                  "non renseigné", "??", "-", "DNP"])
def test_placeholder_cell_keeps_the_player_row(cell):
    rows, errors = _parse(cell)
    assert errors == []
    dupont = next(r for r in rows if r["joueur"] == "7")
    assert dupont["buts"] == 2 and dupont["tirs"] == 4
    assert "exclusions" not in dupont  # non mesuré, jamais 0
    assert box_score.team_totals(rows)["A"]["buts"] == 3


@pytest.mark.parametrize("cell", ["?", "n.c."])
def test_placeholder_in_shots_is_not_measured(cell):
    rows, errors = _parse(cell, column="arrets")
    assert errors == []
    rows, errors = box_score.parse_files([("f.csv", f"equipe;joueur;buts;tirs\nA;7;2;{cell}\n")])
    assert errors == [] and rows[0]["buts"] == 2 and "tirs" not in rows[0]


@pytest.mark.parametrize("cell", ["x", "aucun", "deux", "2?", "-1"])
def test_ambiguous_or_wrong_cells_still_refused(cell):
    rows, errors = _parse(cell)
    assert len(errors) == 1 and "7" not in {r["joueur"] for r in rows}


def test_placeholder_in_combined_goals_shots_and_situation():
    text = "equipe;joueur;G/Sh;EX\nA;7;?;n.c.\nA;8;1/2;1\n"
    rows, errors = box_score.parse_files([("f.csv", text)])
    assert errors == []
    seven = next(r for r in rows if r["joueur"] == "7")
    assert "buts" not in seven and "tirs" not in seven
