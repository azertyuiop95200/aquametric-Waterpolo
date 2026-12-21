"""P1-324 : un extrait demandé près de la fin de la vidéo annonçait une fenêtre au-delà de la vidéo (« 14,4–24,6 s »
pour une vidéo de 20 s) — la fin enregistrée est maintenant celle de l'extrait réellement produit.
P2-222 : le candidat « coup de sifflet » s'affichait en anglais (« Referee-whistle-like audio burst near 3000 Hz. »)
dans le rapport, les extraits et l'export ; texte français, y compris pour les candidats déjà enregistrés."""
import shutil
import subprocess
from pathlib import Path

import pytest

from services.candidate_text import fr_summary, whistle_summary


def _video(tmp_path: Path, seconds: int) -> Path:
    from services.media import ffmpeg_executable
    exe = ffmpeg_executable() or shutil.which("ffmpeg")
    if not exe:
        pytest.skip("ffmpeg absent")
    out = tmp_path / "m.mp4"
    subprocess.run([exe, "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c=blue:s=160x90:d={seconds}",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


def test_clip_near_the_end_reports_the_real_end(tmp_path):
    from services.media import create_clip
    video = _video(tmp_path, 20)
    near_end = create_clip(video, tmp_path / "clips", 17.0, before=2.6, after=7.6)
    assert near_end.start_second == pytest.approx(14.4)
    assert near_end.end_second == pytest.approx(20.0, abs=0.15)
    inside = create_clip(video, tmp_path / "clips", 8.0)
    assert (inside.start_second, inside.end_second) == (4.0, 14.0)


def test_whistle_summary_is_french_and_stays_a_candidate():
    text = whistle_summary(3012.4)
    assert text == "Son ressemblant à un coup de sifflet d'arbitre (pic vers 3012 Hz) — à vérifier."
    legacy = "Referee-whistle-like audio burst near 3000 Hz."
    assert fr_summary(legacy) == whistle_summary(3000)
    assert fr_summary(legacy + " · Fenêtre distante bornée ; aucune copie locale.").endswith("aucune copie locale.")
    assert "Referee" not in fr_summary(legacy + " · x")
    assert fr_summary("Pic d'activité visuelle") == "Pic d'activité visuelle"
    assert fr_summary(None) is None


def test_no_english_whistle_text_left_in_the_audio_pipeline():
    source = (Path(__file__).resolve().parents[1] / "services" / "rapid_match_analysis.py").read_text(encoding="utf-8")
    assert "Referee-whistle-like" not in source and "whistle_summary(whistle.peak_hz)" in source
