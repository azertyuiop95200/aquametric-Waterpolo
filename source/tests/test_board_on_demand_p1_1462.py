"""P1-1462 : fichier d'événements daté par le seul temps vidéo sur un fichier vidéo de match entier.

L'analyse d'un fichier ne lit le bandeau qu'une centaine de fois : sur 12 min (sonde du passage 543), 8 lignes `video_s`
sur 14 rejetées « aucune lecture du tableau à moins de 8 s avant ET après ». Le tableau est désormais relu À LA DEMANDE
sur la vidéo téléversée (2 images, s − 3 et s + 3) ; la période et le chrono restent déduits de lectures réelles par
`clock_at`, jamais extrapolés. Sonde de ce passage (vidéo 1 100 s : Q1, pause, Q2) : 9 → 14 lignes sur 14, toutes justes.
"""
import subprocess
from pathlib import Path

import pytest

from analytics.app_bridge import BOARD_READER, merge_csv_files
from services.scoreboard_on_demand import BoardReader, corroborated

# Lectures rares (une toutes les 40 s) : Q1 qui tourne depuis 8:00 à 0 s.
SPARSE = [{"second": float(t), "period": 1, "clock_seconds": 480 - t, "ocr_confidence": .9} for t in range(0, 400, 40)]
TEXT = "video_s,equipe,joueur,type,issue\n20,A,4,tir,but\n100,B,7,tir,arret\n"


def _obs(second, clock, conf=.9, period=1):
    return {"second": second, "period": period, "clock_seconds": clock, "ocr_confidence": conf}


def test_sans_lecteur_les_lignes_loin_des_lectures_restent_rejetees():
    _, parsed, errors, _ = merge_csv_files([("t.csv", TEXT)], scoreboard=SPARSE)
    assert not parsed and len(errors) == 2 and all("moins de 8 s" in e for e in errors)


def test_lecteur_a_la_demande_date_les_lignes_par_des_lectures_reelles():
    asked = []

    def reader(second, context=None):
        s = float(second)
        asked.append(s)
        return corroborated([_obs(s - 3, int(480 - (s - 3))), _obs(s + 3, int(480 - (s + 3)))], context)

    token = BOARD_READER.set(reader)
    try:
        _, parsed, errors, _ = merge_csv_files([("t.csv", TEXT)], scoreboard=SPARSE)
    finally:
        BOARD_READER.reset(token)
    assert not errors and asked == [20.0, 100.0]
    assert sorted((e["periode"], e["chrono"]) for e in parsed) == [(1, 380.0), (1, 460.0)]
    assert all("lus au tableau" in e["note"] for e in parsed)


def test_lecteur_non_appele_quand_une_lecture_encadre_deja_l_instant():
    calls = []
    token = BOARD_READER.set(lambda s, ctx=None: calls.append(s) or [])
    try:
        _, parsed, errors, _ = merge_csv_files([("t.csv", "video_s,equipe,type,issue\n40,A,tir,but\n")], scoreboard=SPARSE)
    finally:
        BOARD_READER.reset(token)
    assert not calls and not errors and parsed[0]["chrono"] == 440.0


def test_relecture_sans_resultat_garde_la_raison_du_rejet():
    token = BOARD_READER.set(lambda s, ctx=None: [])
    try:
        _, parsed, errors, _ = merge_csv_files([("t.csv", TEXT)], scoreboard=SPARSE)
    finally:
        BOARD_READER.reset(token)
    assert not parsed and all("moins de 8 s" in e for e in errors)


def test_deux_relectures_faibles_admises_seulement_si_elles_se_confirment():
    # Tesseract note 0,39–0,44 des lectures exactes (sonde 543) : deux relectures concordantes suffisent, si elles
    # cadrent aussi avec les lectures fiables voisines de la même période.
    ctx = [(0.0, 1, 480), (40.0, 1, 440)]
    assert corroborated([_obs(17.0, 463, .41), _obs(23.0, 457, .40)], ctx) == [(17.0, 1, 463), (23.0, 1, 457)]
    assert corroborated([_obs(17.0, 463, .41), _obs(23.0, 462, .40)], [(0.0, 1, 480), (40.0, 1, 445)]) == [(17.0, 1, 463), (23.0, 1, 462)]  # arrêté
    assert corroborated([_obs(17.0, 463, .41)], ctx) == []                                  # une seule : jamais
    assert corroborated([_obs(17.0, 463, .41), _obs(23.0, 433, .40)], ctx) == []            # incohérentes
    assert corroborated([_obs(17.0, 463, .41), _obs(23.0, 457, .40, period=2)], ctx) == []  # périodes différentes
    assert corroborated([_obs(17.0, 463, .25), _obs(23.0, 457, .40)], ctx) == []            # trop faible
    assert corroborated([_obs(17.0, 463, .41), _obs(23.0, 466, .40)], ctx) == []            # chrono qui remonte


def test_erreur_systematique_des_deux_relectures_ecartee_par_les_lectures_voisines():
    # « 7:43 » / « 7:37 » lus « 1:43 » / « 1:37 » sur les deux images (même chiffre mal lu) : la paire se confirme
    # elle-même, mais le chrono aurait perdu 6 min en 17 s de vidéo depuis la lecture fiable précédente.
    ctx = [(0.0, 1, 480), (40.0, 1, 440)]
    assert corroborated([_obs(17.0, 103, .41), _obs(23.0, 97, .40)], ctx) == []
    assert corroborated([_obs(17.0, 463, .41), _obs(23.0, 457, .40)]) == []                  # rien pour confirmer
    assert corroborated([_obs(17.0, 463, .41), _obs(23.0, 457, .40)], [(0.0, 2, 480)]) == []  # autre période seulement
    assert corroborated([_obs(17.0, 463, .41), _obs(23.0, 457, .40)], [(0.0, 1, 480)]) == [(17.0, 1, 463), (23.0, 1, 457)]
    # Lectures fiables (≥ 0,45) : règles habituelles de ``usable_readings``, sans exigence de voisines.
    assert corroborated([_obs(17.0, 463), _obs(23.0, 457)]) == [(17.0, 1, 463), (23.0, 1, 457)]


def test_lecteur_borne_par_import(monkeypatch):
    import services.scoreboard_ocr as ocr
    frames = []
    monkeypatch.setattr(ocr, "read_frame_observation", lambda cap, at, rois: frames.append(at))
    reader = BoardReader(Path("/nexiste/pas.mp4"), [{"x": 0, "y": 0, "w": 1, "h": .1}], 600, max_instants=1)
    reader._open = lambda: object()
    assert reader(20) == [] and reader.used == 1 and frames == [17.0, 23.0]
    assert reader(20.1) == [] and reader.skipped == 0          # même instant (à 0,5 s près) : pas relu deux fois
    assert reader(100) == [] and reader.skipped == 1 and frames == [17.0, 23.0]
    assert reader(700) == [] and reader.skipped == 1           # au-delà de la vidéo : rien à relire


def _video(tmp_path):
    font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
    if not font.is_file():
        pytest.skip("police DejaVu absente")
    clock = r"Q1 %{eif\:floor((480-t)/60)\:d}\:%{eif\:mod(floor(480-t)\,60)\:d\:2}"
    out = tmp_path / "m.mp4"
    vf = (f"drawbox=x=0:y=0:w=854:h=48:color=black@1:t=fill,"
          f"drawtext=fontfile={font}:fontsize=26:fontcolor=white:x=20:y=10:text='GRANVILLE 1 - 0 LILLE',"
          f"drawtext=fontfile={font}:fontsize=26:fontcolor=white:x=520:y=10:text='{clock}'")
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=0x1e6fa8:s=854x480:r=10:d=40",
                        "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-pix_fmt", "yuv420p", str(out)],
                       check=True, timeout=120)
    except (FileNotFoundError, subprocess.CalledProcessError):
        pytest.skip("ffmpeg (drawtext) indisponible")
    return out


def test_relecture_reelle_sur_une_video_a_bandeau(tmp_path):
    from services.scoreboard_ocr import ocr_available
    if not ocr_available():
        pytest.skip("OCR indisponible")
    path = _video(tmp_path)
    roi = [{"name": "top_left", "x": 0.0, "y": 0.0, "w": 1.0, "h": 0.1021}]
    reader = BoardReader(path, roi, 40.0, ("GRANVILLE", "LILLE"))
    try:
        got = reader(20.0)
    finally:
        reader.close()
    assert [(round(s), p) for s, p, _ in got] == [(17, 1), (23, 1)]
    assert all(abs(c - (480 - s)) <= 1.5 for s, _, c in got)
    from analytics.scoreboard_clock import clock_at
    period, clock, reason = clock_at(20.0, got)
    assert reason is None and period == 1 and abs(clock - 460) <= 2


def test_relecture_bornee_en_duree(monkeypatch):
    # P2-1465 : timeline d'un match entier (150–300 lignes) : relecture bornée en durée, pas seulement en nombre.
    import services.scoreboard_ocr as ocr
    import services.scoreboard_on_demand as mod
    clock = iter(range(0, 1000, 10))
    monkeypatch.setattr(mod.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(ocr, "read_frame_observation", lambda cap, at, rois: None)
    reader = BoardReader(Path("/nexiste/pas.mp4"), [{"x": 0, "y": 0, "w": 1, "h": .1}], 6000, max_seconds=25)
    reader._open = lambda: object()
    for s in (20, 100, 200, 300, 400):
        reader(s)
    assert (reader.used, reader.skipped) == (3, 2)  # 10 s par instant : arrêt après 30 s ≥ 25 s
