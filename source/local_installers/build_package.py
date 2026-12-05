"""Construit le paquet d'installation locale « AquaMetric-Local.zip » (Windows + macOS + Linux).

    python local_installers/build_package.py [--out dossier]

Contenu : INSTALLER-Windows.bat, INSTALLER-macOS.command, LISEZ-MOI.txt, installers/ et app/ (l'application,
sans tests, caches, bases ni médias). Les droits d'exécution des scripts macOS sont conservés dans le zip.
"""
from __future__ import annotations

import argparse
import stat
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent
TOP = "AquaMetric-Local"
EXCLUDED_DIRS = {"tests", "__pycache__", "local_installers", "uploads", "evidence", ".venv", "venv", ".pytest_cache",
                 "node_modules"}
EXCLUDED_SUFFIXES = {".db", ".pyc", ".sqlite", ".sqlite3", ".log"}

WINDOWS_BAT = (
    "@echo off\r\n"
    "chcp 65001 >nul\r\n"
    "echo Installation d'AquaMetric (analyse de water-polo en local)...\r\n"
    "powershell -NoProfile -ExecutionPolicy Bypass -File \"%~dp0installers\\install_windows.ps1\" %*\r\n"
    "if errorlevel 1 (echo. & echo L'installation a echoue : lisez le message ci-dessus.)\r\n"
    "pause\r\n"
)
MAC_COMMAND = "#!/usr/bin/env bash\ncd \"$(dirname \"$0\")\"\nbash installers/install_unix.sh \"$@\"\nread -r -p \"Appuyez sur Entrée pour fermer.\" _\n"
README = """AquaMetric en local — analyse de water-polo sur votre ordinateur
=================================================================

Pourquoi : les vidéos de match (plusieurs Go) restent sur votre ordinateur. Elles sont analysées sur place
(tableau d'affichage, suivi des joueuses, Tracking 3D) ; seuls les résultats peuvent être envoyés au site
en ligne (« Station d'analyse »).

Installation
------------
Windows : double-cliquez sur INSTALLER-Windows.bat (Python 3.12 est installé automatiquement si besoin).
macOS   : clic droit sur INSTALLER-macOS.command > Ouvrir (la première fois, macOS demande confirmation).
Linux   : bash installers/install_unix.sh

L'installeur propose le module IA avancé (détection YOLO, ~2 Go) : utile surtout avec une carte graphique.
Sans lui, la détection par couleur des bonnets est utilisée.

Utilisation
-----------
Ouvrez « AquaMetric » (Bureau, menu Démarrer ou dossier Applications) : l'application s'ouvre dans sa
propre fenêtre. Fermer cette fenêtre arrête AquaMetric. Créez un compte local (il reste sur ce PC).
Menu AquaMetric › « Ouvrir cette page dans le navigateur » : utile pour la capture d'un onglet vidéo.

Données (jamais effacées par une mise à jour) :
  Windows : %LOCALAPPDATA%\\AquaMetric      macOS : ~/Library/Application Support/AquaMetric

Mise à jour : téléchargez le nouveau paquet et relancez l'installeur.
Désinstallation : supprimez le dossier « app » et « venv » du dossier de données (et les raccourcis) ;
supprimez le dossier entier pour effacer aussi vos matchs.
"""


def _add(zf: zipfile.ZipFile, arcname: str, data: bytes, executable: bool = False) -> None:
    info = zipfile.ZipInfo(arcname, date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    mode = 0o755 if executable else 0o644
    info.external_attr = (stat.S_IFREG | mode) << 16
    zf.writestr(info, data)


def app_files(root: Path = APP):
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if any(part in EXCLUDED_DIRS for part in rel.parts) or not path.is_file():
            continue
        if path.suffix.lower() in EXCLUDED_SUFFIXES:
            continue
        yield rel, path


def build(out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{TOP}.zip"
    with zipfile.ZipFile(target, "w") as zf:
        _add(zf, f"{TOP}/INSTALLER-Windows.bat", WINDOWS_BAT.encode("utf-8"))
        _add(zf, f"{TOP}/INSTALLER-macOS.command", MAC_COMMAND.encode("utf-8"), executable=True)
        _add(zf, f"{TOP}/LISEZ-MOI.txt", README.replace("\n", "\r\n").encode("utf-8"))
        _add(zf, f"{TOP}/installers/install_windows.ps1",
             ("﻿" + (HERE / "install_windows.ps1").read_text(encoding="utf-8")).replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8"))
        _add(zf, f"{TOP}/installers/install_unix.sh", (HERE / "install_unix.sh").read_bytes(), executable=True)
        for rel, path in app_files():
            _add(zf, f"{TOP}/app/{rel.as_posix()}", path.read_bytes(), executable=path.suffix == ".sh")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(APP / "dist"))
    print(build(Path(parser.parse_args().out)))
