"""P2-200 : vidéo sans durée ni index lue directement (logiciel local) → refus explicite, pas une analyse vide."""
import shutil
import subprocess

import pytest

pytest.importorskip("cv2")

from tracking3d.config import Config
from tracking3d.pipeline import run


class _Track:
    def camera_at(self, t):
        return None


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg requis")
def test_live_webm_refused_with_clear_message(tmp_path):
    video = tmp_path / "ecran.webm"
    with video.open("wb") as fh:
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc=size=320x180:rate=25:duration=4", "-c:v", "libvpx", "-b:v", "300k", "-f", "webm",
                        "pipe:1"], stdout=fh, check=True)
    with pytest.raises(ValueError, match="sans durée"):
        run(video, _Track(), tmp_path / "res", Config(), overlay=False, ocr=False, log=lambda *a: None)
