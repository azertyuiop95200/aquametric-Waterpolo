"""P2-2860 : tableau d'équipes de mi-temps contrôlé, vidéo arrêtée EN COURS de P1 : les feuilles par joueuse de P1 et P2 reçues
(en attente) départagent équipe par équipe l'écart avec le tableau lu (sonde 726)."""
from analytics.app_bridge import _mid_p1_quarter_sheets_note, _sheet_video_end_check

TEAM = {"halves": True, "doc": "tableau", 1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}}
OCR = {"left": 1, "right": 0}
NAMES = {"A": "Granville", "B": "Lille"}
Q = {1: {"A": 1, "B": 1}, 2: {"A": 0, "B": 0}}


def test_note_per_team():
    note = _mid_p1_quarter_sheets_note(40.0, OCR, "left", dict(TEAM, other=Q), NAMES, "à 49,9 s", "non filmée")
    assert "comptent 1–1 en P1 et 0–0 en P2" in note
    assert ("pour Granville, les feuilles comptent 1 but en MT1 (autant que le tableau lu en P1, et aucun autre d'après la "
            "feuille dans la fin de P1), le tableau d'équipes de MT1 en compte 2 : l'un des deux fichiers est à vérifier") in note
    assert ("pour Lille, le but de la feuille de P1 absent du tableau lu à 49,9 s peut avoir été marqué dans la fin de P1 "
            "(non filmée), comme le compte aussi le tableau d'équipes de MT1") in note
    assert note.endswith("(rien n'est corrigé).")


def test_no_note_otherwise():
    g = dict(TEAM, other=Q)
    assert _mid_p1_quarter_sheets_note(0.0, OCR, "left", g, NAMES, "", "non filmée") == ""          # fin de P1 lue : P2-2852
    assert _mid_p1_quarter_sheets_note(40.0, OCR, None, g, NAMES, "", "non filmée") == ""           # côtés non prouvés
    assert _mid_p1_quarter_sheets_note(40.0, OCR, "left", g, None, "", "non filmée") == ""          # noms inconnus
    assert _mid_p1_quarter_sheets_note(40.0, {"left": 1, "right": 1}, "left", g, NAMES, "", "x") == ""  # aucun but expliqué
    assert _mid_p1_quarter_sheets_note(40.0, {"left": 2, "right": 0}, "left", g, NAMES, "", "x") == ""  # feuille sous le tableau
    assert _mid_p1_quarter_sheets_note(40.0, OCR, "left", dict(TEAM, other={1: Q[1]}), NAMES, "", "x") == ""  # P2 non reçue
    assert _mid_p1_quarter_sheets_note(40.0, OCR, "left", dict(TEAM, doc="feuille", other=Q), NAMES, "", "x") == ""


def test_in_video_end_check_message():
    check = {"status": "partiel", "message": "Dernier score relu au tableau à 50 s : 1–0 ; la lecture du tableau peut s'arrêter "
                                             "avant la fin du match."}
    out = _sheet_video_end_check(check, {"period": 1, "clock": 40, "second": 49.9}, OCR, "left", dict(TEAM, other=Q),
                                 team_names=NAMES)
    assert "seuls des buts marqués à la fin de P1 ou en P2" in out["message"]
    assert "pour Lille, le but de la feuille de P1 absent du tableau lu à 49,9 s" in out["message"]
    assert out["message"].endswith("(rien n'est corrigé).")
    without = _sheet_video_end_check(check, {"period": 1, "clock": 40, "second": 49.9}, OCR, "left", dict(TEAM, other=Q))
    assert "feuilles par joueuse" not in without["message"]
