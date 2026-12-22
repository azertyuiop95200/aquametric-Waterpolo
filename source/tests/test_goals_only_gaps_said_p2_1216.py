"""P2-1216 : codage de buts seuls (tirs manqués rejetés ou non codés) comparé au tableau d'équipes / à la feuille par joueuse :
« Tirs : Caen 13 dans le tableau, 2 codés » se lisait comme un décompte alors que le rapport dit les tirs « non mesurés »."""
from analytics import events as ev
from analytics import team_sheet
from analytics.box_score import compare_with_coding

HEAD = "periode,chrono,equipe,joueur,type,issue\n"
SHEET = {"A": {"buts": 6, "tirs": 13, "arrets": 9}, "B": {"buts": 3, "tirs": 9}}
NAMES = {"A": "Caen", "B": "Sète"}


def _rows(text):
    rows, errors = ev.load_events(text)
    assert not errors
    return rows


def test_team_sheet_gap_says_goals_only():
    gaps = team_sheet.coding_gaps(SHEET, _rows(HEAD + "1,7:00,A,3,tir,but\n1,5:00,B,7,tir,but\n2,7:00,A,3,tir,but\n"), NAMES)
    assert ("Tirs : Caen 13 dans le tableau, 2 codés (seuls les buts de Caen sont codés : tirs manqués non codés) ; "
            "Sète 9 dans le tableau, 1 codé (seuls les buts de Sète sont codés : tirs manqués non codés)") in gaps, gaps


def test_team_sheet_gap_plain_when_misses_coded():
    gaps = team_sheet.coding_gaps(SHEET, _rows(HEAD + "1,7:00,A,3,tir,but\n1,6:00,A,3,tir,arret\n1,5:00,B,7,tir,hors_cadre\n"), NAMES)
    assert "Tirs : Caen 13 dans le tableau, 2 codés ; Sète 9 dans le tableau, 1 codé" in gaps, gaps
    assert not any("seuls les buts" in g for g in gaps)


def test_box_note_only_without_any_miss():
    box = [dict(equipe="A", joueur="3", buts=4, tirs=8)]
    out = compare_with_coding(box, _rows(HEAD + "1,7:00,A,3,tir,but\n"), NAMES)
    assert out[-1] == "Tirs : seuls des buts sont codés (Caen) — tirs manqués non codés, d'où probablement les écarts de tirs ci-dessus."
    out = compare_with_coding(box, _rows(HEAD + "1,7:00,A,3,tir,but\n1,6:00,A,3,tir,arret\n"), NAMES)
    assert not any("seuls des buts" in m for m in out) and "Caen #3 : 8 tirs sur la feuille, 2 dans le codage." in out
