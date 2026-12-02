"""Application locale (Windows / macOS) : dossier de données durable, réglages, paquet d'installation."""
import json
import stat
import zipfile
from pathlib import Path

import aquametric_local as local
from local_installers import build_package


def test_data_dir_per_platform(tmp_path):
    assert local.data_dir("win32", {"LOCALAPPDATA": r"C:\Users\x\AppData\Local"}, tmp_path).name == "AquaMetric"
    assert "AppData" in str(local.data_dir("win32", {"LOCALAPPDATA": r"C:\Users\x\AppData\Local"}, tmp_path))
    assert local.data_dir("darwin", {}, tmp_path) == tmp_path / "Library" / "Application Support" / "AquaMetric"
    assert local.data_dir("linux", {}, tmp_path) == tmp_path / ".local" / "share" / "AquaMetric"
    assert local.data_dir("linux", {"AQUAMETRIC_DATA_DIR": str(tmp_path / "x")}, tmp_path) == tmp_path / "x"


def test_settings_keep_one_secret_and_environment_is_durable(tmp_path):
    first = local.load_settings(tmp_path)
    assert first["secret_key"] == local.load_settings(tmp_path)["secret_key"] and first["port"] == local.DEFAULT_PORT
    env = local.local_environment(tmp_path, first)
    assert env["DATABASE_URL"].endswith("/aquametric.db") and env["DATABASE_URL"].startswith("sqlite:///")
    assert Path(env["UPLOAD_DIR"]).is_dir() and Path(env["EVIDENCE_DIR"]).is_dir()
    assert int(env["MAX_UPLOAD_MB"]) >= 10000 and env["AQUAMETRIC_LOCAL"] == "1"
    assert "AQUAMETRIC_YOLO_MODEL" not in env
    local.set_setting(tmp_path, "yolo_model", str(tmp_path / "models" / "yolov8n.pt"))
    assert local.local_environment(tmp_path, local.load_settings(tmp_path))["AQUAMETRIC_YOLO_MODEL"].endswith("yolov8n.pt")
    try:
        local.set_setting(tmp_path, "secret_key", "x")
        raise AssertionError("réglage protégé modifiable")
    except ValueError:
        pass


def test_free_port_returns_usable_port():
    import socket
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        taken = busy.getsockname()[1]
        busy.listen()
        port = local.free_port(taken)
    assert port != taken and port > 0


def test_package_contains_installers_app_and_no_tests(tmp_path):
    target = build_package.build(tmp_path)
    with zipfile.ZipFile(target) as zf:
        names = zf.namelist()
        top = "AquaMetric-Local/"
        for needed in ("INSTALLER-Windows.bat", "INSTALLER-macOS.command", "LISEZ-MOI.txt",
                       "installers/install_windows.ps1", "installers/install_unix.sh",
                       "app/aquametric_local.py", "app/main.py", "app/requirements.txt", "app/tracking3d/pipeline.py"):
            assert top + needed in names, needed
        assert not any("/tests/" in n or n.endswith(".db") or "__pycache__" in n for n in names)
        mode = zf.getinfo(top + "INSTALLER-macOS.command").external_attr >> 16
        assert mode & stat.S_IXUSR
        assert b"\r\n" in zf.read(top + "INSTALLER-Windows.bat")
        assert zf.read(top + "installers/install_windows.ps1").startswith("\ufeff".encode("utf-8"))


def test_network_and_colour_detections_are_merged_without_duplicates():
    import numpy as np
    from tracking3d.detect import Detection, merge_detections
    X = np.zeros(3)
    colour = [Detection("A", 100, 100, 5, 1.0, X), Detection("B", 300, 120, 5, 1.0, X)]
    net = [Detection("A", 103, 101, 6, 1.0, X),      # même joueuse : doublon
           Detection("B", 103, 101, 6, 1.0, X),      # autre équipe au même endroit : gardée
           Detection("A", 500, 200, 6, 1.0, X)]      # bonnet raté par la couleur : ajouté
    merged = merge_detections(colour, net)
    assert len(merged) == 4 and sum(d.cls == "A" for d in merged) == 2
