"""AquaMetric en local (Windows / macOS / Linux) : l'application complète tourne sur ce PC.

Les vidéos ne quittent pas l'ordinateur : elles sont analysées sur place (tableau d'affichage, suivi vidéo,
Tracking 3D). Les données vivent dans un dossier utilisateur durable (pas dans un dossier temporaire) :

  Windows : %LOCALAPPDATA%\\AquaMetric        macOS : ~/Library/Application Support/AquaMetric
  Linux   : ~/.local/share/AquaMetric

Lancement : ``python aquametric_local.py`` (les installeurs créent un raccourci qui fait exactement cela).
Seule la bibliothèque standard est utilisée avant le démarrage du serveur.
"""
from __future__ import annotations

import json
import os
import secrets
import socket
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


def stop_stale_processes() -> int:
    """R45 : au lancement, arrête les Python d'AquaMetric restés ouverts (serveur bloqué, calculs d'une analyse
    plantée) : ils gardaient la mémoire vive et le port. Seulement les Python de l'environnement d'AquaMetric,
    jamais ce processus-ci. Windows seulement ; sans effet ailleurs."""
    if os.name != "nt":
        return 0
    import subprocess
    venv = str(Path(sys.executable).resolve().parent.parent).replace("'", "''")
    keep = f"{os.getpid()},{os.getppid()}"
    # Python d'AquaMetric : lancés depuis son environnement ou sur son code ; plus leurs processus enfants
    # (calculs de calibration en processus séparés). Ce lanceur et son parent sont épargnés.
    ps = ("$keep=@(" + keep + ");"
          "$all=Get-CimInstance Win32_Process -Filter \"Name='python.exe' OR Name='pythonw.exe'\";"
          "$ids=@($all | Where-Object { $_.ExecutablePath -like '" + venv + "*' -or $_.CommandLine -like '*AquaMetric*' }"
          " | ForEach-Object { $_.ProcessId });"
          "$ids+=@($all | Where-Object { $ids -contains $_.ParentProcessId } | ForEach-Object { $_.ProcessId });"
          "$n=0;foreach($i in ($ids | Sort-Object -Unique)){ if($keep -notcontains $i){"
          " Stop-Process -Id $i -Force -ErrorAction SilentlyContinue; $n++ } };$n")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                           capture_output=True, text=True, timeout=60)
        n = int((r.stdout or "0").strip().splitlines()[-1] or 0)
    except Exception:  # noqa: BLE001
        return 0
    if n:
        print(f"{n} ancien(s) processus AquaMetric arrêté(s) (mémoire libérée).")
    return n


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


def _open_when_ready(url: str, port: int, timeout: float = 90.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                webbrowser.open(url)
                return
        time.sleep(0.5)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    root = data_dir()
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
        # jusqu'à 2 min (un calcul lourd peut retarder l'arrêt) ; on ne change jamais de port au redémarrage :
        # la page ouverte sur l'ancien port doit retrouver le logiciel
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline and free_port(settings["port"]) != settings["port"]:
            time.sleep(0.5)
        if free_port(settings["port"]) != settings["port"]:
            print("L'ancienne version d'AquaMetric occupe encore le port : fermez sa fenêtre puis relancez AquaMetric.")
            time.sleep(30)
            return 1
    if "--wait-port" not in argv:
        stop_stale_processes()
    port = free_port(settings["port"])
    url = f"http://127.0.0.1:{port}"
    print(f"AquaMetric local : {url}\nDonnées : {root}\nFermer cette fenêtre arrête AquaMetric.")
    if "--no-browser" not in argv:
        threading.Thread(target=_open_when_ready, args=(url, port), daemon=True).start()
    os.chdir(APP_DIR)
    sys.path.insert(0, str(APP_DIR))
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
