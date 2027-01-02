"""P2-2852 : tableau d'équipes de mi-temps contrôlé, vidéo arrêtée à la fin de P1 : les feuilles par joueuse de P1 et P2 reçues
(en attente de P3, P4) qui comptent en P1 le score lu et aucun but en P2 sont dites (le tableau d'équipes de MT1 est en cause)."""
from analytics.app_bridge import _half_quarter_sheets_note, _sheet_video_end_check

TEAM = {"halves": True, "doc": "tableau", 1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}}
OCR = {"left": 1, "right": 1}


def test_note_when_quarter_sheets_agree_with_board():
    goals = dict(TEAM, other={1: {"A": 1, "B": 1}, 2: {"A": 0, "B": 0}})
    note = _half_quarter_sheets_note(0.0, OCR, "left", goals)
    assert "comptent 1–1 en P1, comme le tableau lu à la fin de P1, et aucun but en P2" in note
    assert "le tableau d'équipes de MT1 est plutôt à vérifier" in note


def test_no_note_otherwise():
    agree = {1: {"A": 1, "B": 1}, 2: {"A": 0, "B": 0}}
    assert _half_quarter_sheets_note(0.0, OCR, "left", dict(TEAM, other={1: {"A": 1, "B": 1}, 2: {"A": 1, "B": 0}})) == ""
    assert _half_quarter_sheets_note(0.0, OCR, "left", dict(TEAM, other={1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}})) == ""
    assert _half_quarter_sheets_note(0.0, OCR, None, dict(TEAM, other=agree)) == ""        # côtés non prouvés
    assert _half_quarter_sheets_note(20.0, OCR, "left", dict(TEAM, other=agree)) == ""     # fin de P1 non lue
    assert _half_quarter_sheets_note(0.0, OCR, "left", dict(TEAM, other={1: {"A": 1, "B": 1}})) == ""  # P2 non reçue
    assert _half_quarter_sheets_note(0.0, OCR, "left", TEAM) == ""
    assert _half_quarter_sheets_note(0.0, OCR, "left", dict(TEAM, doc="feuille", other=agree)) == ""


def test_in_video_end_check_message():
    check = {"status": "partiel", "message": "Dernier score relu au tableau à 120 s : 1–1 ; la lecture du tableau peut s'arrêter "
                                             "avant la fin du match."}
    goals = dict(TEAM, other={1: {"A": 1, "B": 1}, 2: {"A": 0, "B": 0}})
    out = _sheet_video_end_check(check, {"period": 1, "clock": 0, "second": 119.8}, OCR, "left", goals)
    assert "seuls des buts marqués en P2" in out["message"]
    assert out["message"].endswith("le tableau d'équipes de MT1 est plutôt à vérifier (rien n'est corrigé).")
