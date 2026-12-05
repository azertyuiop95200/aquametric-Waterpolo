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


def test_app_window_uses_edge_or_chrome_with_a_dedicated_profile(tmp_path):
    env = {"PROGRAMFILES(X86)": r"C:\Program Files (x86)", "PROGRAMFILES": r"C:\Program Files"}
    edge = str(Path(r"C:\Program Files (x86)") / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    cmd = local.app_browser_command("http://127.0.0.1:8765", tmp_path / "nav", "win32", env, exists=lambda p: p == edge)
    assert cmd[0] == edge and "--app=http://127.0.0.1:8765" in cmd
    assert f"--user-data-dir={tmp_path / 'nav'}" in cmd           # processus à part : fermer = arrêter
    mac = local.app_browser_command("http://x", tmp_path, "darwin", {},
                                    exists=lambda p: p.startswith("/Applications/Google Chrome.app"))
    assert mac[0].endswith("Google Chrome") and "--app=http://x" in mac
    linux = local.app_browser_command("http://x", tmp_path, "linux", {}, exists=lambda p: True,
                                      which=lambda n: "/usr/bin/chromium" if n == "chromium" else None)
    assert linux[0] == "/usr/bin/chromium"
    assert local.app_browser_command("http://x", tmp_path, "win32", env, exists=lambda p: False) is None


def test_launcher_without_console_writes_a_log(tmp_path, monkeypatch):
    monkeypatch.setattr(local.sys, "stdout", None)
    monkeypatch.setattr(local.sys, "stderr", None)
    local._log_to_file_without_console(tmp_path)
    print("message sans console")
    local.sys.stdout.flush()
    assert "message sans console" in (tmp_path / "aquametric.log").read_text(encoding="utf-8")


def test_wait_until_listening_stops_when_server_died():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    assert local.wait_until_listening(port, timeout=5, alive=lambda: False) is False


def test_package_ships_window_icons(tmp_path):
    target = build_package.build(tmp_path)
    with zipfile.ZipFile(target) as zf:
        names = zf.namelist()
    for icon in ("aquametric.ico", "icon-1024.png", "icon-512.png", "icon-maskable-512.png"):
        assert f"AquaMetric-Local/app/static/icons/{icon}" in names, icon


def test_native_window_keeps_login_and_allows_downloads(tmp_path, monkeypatch):
    import sys
    import types
    calls = {}
    fake = types.ModuleType("webview")
    fake.settings = {}

    class Window:
        def get_current_url(self):
            return "http://127.0.0.1:8765/matches"

    def create_window(title, url, **kw):
        calls["window"] = (title, url, kw)
        return Window()

    fake.create_window = create_window
    fake.start = lambda **kw: calls.setdefault("start", kw)
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.delitem(sys.modules, "webview.menu", raising=False)
    assert local.open_native_window("http://127.0.0.1:8765", tmp_path) is True
    assert calls["window"][0] == "AquaMetric" and calls["window"][1] == "http://127.0.0.1:8765"
    assert calls["start"]["private_mode"] is False and calls["start"]["storage_path"] == str(tmp_path / "fenetre")
    assert fake.settings["ALLOW_DOWNLOADS"] is True

    def broken(**kw):
        raise RuntimeError("WebView2 absent")
    fake.start = broken
    assert local.open_native_window("http://127.0.0.1:8765", tmp_path) is False
