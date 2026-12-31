"""P1-2310 : deux fichiers importés, le 1er (« Q1.mp4 », 90 s, filmé des tribunes) sans aucune lecture du tableau, le 2e
ouvert en Q2 6:00 (2:00 de Q2 déjà jouées, plus que les 90 s du fichier 1) : P1-2300 ne voyait rien et le rapport disait
« Période Q1 absente de la vidéo » alors que le fichier 1 peut la montrer (le but codé P1 y renvoie)."""
from services.analysis_diagnostics import analysis_diagnostics, video_start_unread_files

PARTS = [{"index": 1, "name": "Q1.mp4", "offset": 0.0, "duration": 90.0},
         {"index": 2, "name": "Q2.mp4", "offset": 90.0, "duration": 90.0}]


def _obs(second, home, away, period, clock):
    m, s = divmod(clock, 60)
    return {"second": float(second), "home_score": home, "away_score": away, "period": period, "clock_seconds": clock,
            "ocr_confidence": .93, "raw_text": f"GRANVILLE {home} - {away} LILLE Q{period} {m}:{s:02d}"}


def _q2_rows():
    return [_obs(102.7 + k * 3, 1, 0, 2, 347 - k * 3) for k in range(10)]


def test_unread_first_file_says_unread_not_absent():
    rows = _q2_rows()
    found = video_start_unread_files(rows, PARTS)
    assert found and found["period"] == 2 and [f["index"] for f in found["files"]] == [1]
    msg = analysis_diagnostics({"observations": rows, "candidates": [], "summary": {}}, [], period_s=480,
                               file_parts=PARTS)
    assert "absente de la vidéo" not in msg["message"]
    assert ("Période Q1 jamais lue au tableau de score : le fichier 1 (Q1.mp4, 1:30), avant celui de la première lecture "
            "(Q2 5:47 à 102,7 s), n’a aucune lecture du tableau — cette période peut y être filmée") in msg["message"]
    assert msg["unread_periods"] == [1]
    # Sans manifeste (vidéo d'un seul fichier) : inchangé.
    assert "Période Q1 absente de la vidéo" in analysis_diagnostics(
        {"observations": rows, "candidates": []}, [], period_s=480)["message"]


def test_first_file_read_or_too_short_keeps_absent():
    # Le fichier 1 a des lectures (même seulement de Q2) : rien de nouveau.
    rows = [_obs(10 + k * 3, 0, 0, 2, 470 - k * 3) for k in range(5)] + _q2_rows()
    assert video_start_unread_files(rows, PARTS) is None
    # Fichier 1 de 10 s seulement : trop court pour une période.
    short = [{"index": 1, "name": "a.mp4", "offset": 0.0, "duration": 10.0},
             {"index": 2, "name": "b.mp4", "offset": 10.0, "duration": 170.0}]
    assert video_start_unread_files(_q2_rows(), short) is None
    # Première lecture dans le fichier 1 lui-même : rien.
    assert video_start_unread_files([_obs(5 + k * 3, 0, 0, 2, 470 - k * 3) for k in range(5)], PARTS) is None


def test_assumed_q2_start_gives_the_larger_gap_p1_2312():
    # P1-2312 : durée non réglée : le début de Q2 « peut-être absent » comptait le fichier 1 comme du jeu de Q2 (0:30) ;
    # s'il montre Q1, 2:00 de Q2 manquent.
    msg = analysis_diagnostics({"observations": _q2_rows(), "candidates": []}, [], period_s=None,
                               file_parts=PARTS)["message"]
    assert "Début de Q2 peut-être absent de la vidéo : première lecture du tableau Q2 5:47 à 102,7 s de la vidéo : au moins 0:30" in msg
    assert ("compté depuis le début de la vidéo ; si le fichier 1, sans lecture du tableau, montre une période d'avant, "
            "2:00 de Q2 non filmées") in msg
    plain = analysis_diagnostics({"observations": _q2_rows(), "candidates": []}, [], period_s=None)["message"]
    assert "au moins 0:30" not in plain and "si le fichier 1" not in plain
    diag = analysis_diagnostics({"observations": _q2_rows(), "candidates": []}, [], period_s=None, file_parts=PARTS)
    assert diag["assumed_video_start"]["unread_files"] == {"files": [1], "q1": False, "missing_if_earlier_s": 120.3}


def test_first_reading_in_q1_after_unread_file_p1_2313():
    # P1-2313 : fichier 1 sans lecture, première lecture Q1 1:37 à 102,7 s : le fichier 1 était compté comme du jeu de Q1
    # (4:40 non filmées si 8:00) ; s'il ne montre pas de jeu de Q1 (échauffement), 6:10.
    rows = [_obs(102.7 + k * 3, 1, 0, 1, 97 - k * 3) for k in range(10)]
    diag = analysis_diagnostics({"observations": rows, "candidates": []}, [], period_s=None, file_parts=PARTS)
    assert "jamais lue" not in diag["message"]
    assert ("au moins 4:40 de jeu non filmées si les périodes durent 8:00 (durée de période non réglée" in diag["message"])
    assert ("si le fichier 1, sans lecture du tableau, ne montre pas de jeu de Q1 (échauffement, présentation), 6:10 de Q1 "
            "non filmées") in diag["message"]
    assert diag["assumed_video_start"]["unread_files"]["q1"] is True
