"""AquaMetric en local (Windows / macOS / Linux) : l'application complète tourne sur ce PC.

Les vidéos ne quittent pas l'ordinateur : elles sont analysées sur place (tableau d'affichage, suivi vidéo,
Tracking 3D). Les données vivent dans un dossier utilisateur durable (pas dans un dossier temporaire) :

  Windows : %LOCALAPPDATA%\\AquaMetric        macOS : ~/Library/Application Support/AquaMetric
  Linux   : ~/.local/share/AquaMetric

Lancement : ``python aquametric_local.py`` (les installeurs créent un raccourci qui fait exactement cela).
L'interface s'ouvre dans sa propre fenêtre « AquaMetric » (pywebview), à défaut dans une fenêtre application
d'Edge / Chrome ; fermer la fenêtre arrête le logiciel. ``--browser`` : onglet du navigateur habituel.
``--no-browser`` : serveur seul.
Seule la bibliothèque standard est utilisée avant le démarrage du serveur.
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
DEFAULT_PORT = 8765


def data_dir(platform: str | None = None, env: dict | None = None, home: Path | None = None) -> Path:
    """Dossier de données durable selon le système (surchargé par AQUAMETRIC_DATA_DIR)."""
    env = os.environ if env is None else env
    platform = platform or sys.platform
    home = home or Path.home()
    if env.get("AQUAMETRIC_DATA_DIR"):
        return Path(env["AQUAMETRIC_DATA_DIR"])
    if platform.startswith("win"):
        base = env.get("LOCALAPPDATA") or str(home / "AppData" / "Local")
        return Path(base) / "AquaMetric"
    if platform == "darwin":
        return home / "Library" / "Application Support" / "AquaMetric"
    return Path(env.get("XDG_DATA_HOME") or home / ".local" / "share") / "AquaMetric"


def load_settings(root: Path) -> dict:
    """Réglages locaux (clé de session générée une fois, port, site en ligne pour l'envoi des résultats)."""
    path = root / "settings.json"
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    changed = False
    if not settings.get("secret_key"):
        settings["secret_key"] = secrets.token_urlsafe(48)
        changed = True
    if not isinstance(settings.get("port"), int):
        settings["port"] = DEFAULT_PORT
        changed = True
    if changed:
        root.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    return settings


def set_setting(root: Path, key: str, value) -> dict:
    """Modifie un réglage (utilisé par les installeurs : ``--set yolo_model=...``)."""
    settings = load_settings(root)
    if key not in {"yolo_model", "port", "max_upload_mb", "tracking3d_max_segment_s", "remote_url"}:
        raise ValueError(f"réglage inconnu : {key}")
    if key in {"port", "max_upload_mb", "tracking3d_max_segment_s"}:
        value = int(value)
    settings[key] = value
    (root / "settings.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")
    return settings


def local_environment(root: Path, settings: dict) -> dict:
    """Variables d'environnement du mode local : base SQLite et médias dans le dossier durable, gros fichiers."""
    for sub in ("uploads", "evidence"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    env = {
        "AQUAMETRIC_LOCAL": "1",
        "DATABASE_URL": "sqlite:///" + (root / "aquametric.db").as_posix(),
        "UPLOAD_DIR": str(root / "uploads"),
        "EVIDENCE_DIR": str(root / "evidence"),
        "TRACKING3D_MAX_SEGMENT_S": str(settings.get("tracking3d_max_segment_s") or 4 * 3600),  # match entier
        "SECRET_KEY": settings["secret_key"],
        "MAX_UPLOAD_MB": str(settings.get("max_upload_mb") or 20000),   # matchs entiers : pas de transfert internet
        "AQUAMETRIC_SETTINGS": str(root / "settings.json"),
    }
    model = settings.get("yolo_model")
    if model:
        env["AQUAMETRIC_YOLO_MODEL"] = str(model)
    return env


def free_port(preferred: int) -> int:
    """Le port préféré s'il est libre, sinon un port libre attribué par le système."""
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("Aucun port local disponible.")


def wait_until_listening(port: int, timeout: float = 180.0, alive=lambda: True) -> bool:
    """Attend que le serveur local réponde (``alive`` permet d'abandonner si le serveur s'est arrêté)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and alive():
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.3)
    return False


def app_browser_command(url: str, profile_dir: Path, platform: str | None = None, env: dict | None = None,
                        exists=os.path.exists, which=shutil.which) -> list[str] | None:
    """Commande qui ouvre l'adresse dans une fenêtre « application » d'Edge ou de Chrome (sans onglets ni barre
    d'adresse). Le profil dédié garantit un processus à part, qui se termine quand la fenêtre est fermée."""
    env = os.environ if env is None else env
    platform = platform or sys.platform
    candidates: list[str] = []
    if platform.startswith("win"):
        for base in (env.get("PROGRAMFILES(X86)"), env.get("PROGRAMFILES"), env.get("LOCALAPPDATA")):
            if base:
                candidates.append(str(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"))
                candidates.append(str(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"))
    elif platform == "darwin":
        for apps in ("/Applications", str(Path.home() / "Applications")):
            candidates.append(f"{apps}/Google Chrome.app/Contents/MacOS/Google Chrome")
            candidates.append(f"{apps}/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")
            candidates.append(f"{apps}/Chromium.app/Contents/MacOS/Chromium")
    else:
        for name in ("microsoft-edge", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
            found = which(name)
            if found:
                candidates.append(found)
    for exe in candidates:
        if exists(exe):
            return [exe, f"--app={url}", f"--user-data-dir={profile_dir}", "--no-first-run",
                    "--no-default-browser-check", "--window-size=1400,900"]
    return None


def open_native_window(url: str, root: Path) -> bool:
    """Fenêtre native « AquaMetric » (pywebview : WebView2 sur Windows, WebKit sur macOS). Bloque jusqu'à la
    fermeture de la fenêtre. Renvoie False si pywebview est absent ou ne peut pas s'ouvrir."""
    try:
        import webview
    except Exception:
        return False
    try:
        try:
            webview.settings["ALLOW_DOWNLOADS"] = True          # exports (PDF, CSV, vidéos) enregistrés sur le PC
            webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
        except Exception:
            pass
        window = webview.create_window("AquaMetric", url, width=1400, height=900, min_size=(960, 640),
                                       text_select=True)
        menu = None
        try:
            from webview.menu import Menu, MenuAction

            def open_in_browser():
                webbrowser.open(window.get_current_url() or url)

            menu = [Menu("AquaMetric", [
                MenuAction("Ouvrir cette page dans le navigateur", open_in_browser),
                MenuAction("Recharger", lambda: window.load_url(window.get_current_url() or url)),
            ])]
        except Exception:
            menu = None
        options = {"private_mode": False, "storage_path": str(root / "fenetre")}   # garde la connexion
        if sys.platform.startswith("win"):
            options["gui"] = "edgechromium"
        if menu:
            options["menu"] = menu
        webview.start(**options)
        return True
    except Exception as exc:  # WebView2 absent, bibliothèque incomplète…
        print(f"Fenêtre AquaMetric indisponible ({exc}) : ouverture dans le navigateur.")
        return False


def open_app_browser(url: str, root: Path) -> bool:
    """Fenêtre « application » d'Edge / Chrome. True si la fenêtre a été ouverte puis fermée par l'utilisateur."""
    command = app_browser_command(url, root / "navigateur")
    if not command:
        return False
    started = time.monotonic()
    try:
        subprocess.run(command, check=False)
    except OSError:
        return False
    # Moins de 5 s : le navigateur a confié la fenêtre à une instance déjà ouverte. Le serveur doit rester actif.
    return time.monotonic() - started > 5


def _log_to_file_without_console(root: Path) -> None:
    """Lancé sans console (pythonw) : les messages vont dans aquametric.log au lieu d'être perdus."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    root.mkdir(parents=True, exist_ok=True)
    log = open(root / "aquametric.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log


def _serve_until_interrupted(thread: threading.Thread, server) -> None:
    try:
        while thread.is_alive():
            thread.join(0.5)
    except KeyboardInterrupt:
        server.should_exit = True
        thread.join(10)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    root = data_dir()
    _log_to_file_without_console(root)
    if "--set" in argv:
        key, _, value = argv[argv.index("--set") + 1].partition("=")
        set_setting(root, key.strip(), value.strip())
        print(f"Réglage enregistré : {key.strip()}")
        return 0
    if "--data-dir" in argv:
        print(root)
        return 0
    settings = load_settings(root)
    os.environ.update(local_environment(root, settings))
    if "--wait-port" in argv:          # redémarrage demandé depuis l'appli : attendre que l'ancien serveur libère le port
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and free_port(settings["port"]) != settings["port"]:
            time.sleep(0.5)
    port = free_port(settings["port"])
    url = f"http://127.0.0.1:{port}"
    print(f"AquaMetric local : {url}\nDonnées : {root}")
    os.chdir(APP_DIR)
    sys.path.insert(0, str(APP_DIR))
    import uvicorn

    if "--no-browser" in argv:          # serveur seul (tests automatiques, usage avancé)
        uvicorn.run("main:app", host="127.0.0.1", port=port, log_level="warning")
        return 0

    server = uvicorn.Server(uvicorn.Config("main:app", host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, name="aquametric-server", daemon=True)
    thread.start()
    if not wait_until_listening(port, alive=thread.is_alive):
        print("AquaMetric n'a pas pu démarrer (voir les messages ci-dessus).")
        server.should_exit = True
        return 1

    if "--browser" not in argv:
        # 1) vraie fenêtre AquaMetric, 2) fenêtre « application » d'Edge / Chrome. Fermer la fenêtre arrête tout.
        if open_native_window(url, root) or open_app_browser(url, root):
            server.should_exit = True
            thread.join(10)
            return 0

    # Dernier recours (ou --browser) : onglet du navigateur habituel, le serveur tourne tant que la console est ouverte.
    print("Fermer cette fenêtre arrête AquaMetric.")
    webbrowser.open(url)
    _serve_until_interrupted(thread, server)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
