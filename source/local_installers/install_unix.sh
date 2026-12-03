#!/usr/bin/env bash
# Installation d'AquaMetric en local sur macOS (et Linux).
# Copie l'application dans le dossier de données, crée un environnement Python dédié, installe les
# dépendances et crée un lanceur « AquaMetric ». Les données ne sont jamais effacées par une mise à jour.
# Options : --ia (module IA YOLO), --no-ia, --no-shortcut, --quiet
set -euo pipefail
PACKAGE="$(cd "$(dirname "$0")/.." && pwd)"
SOURCE="$PACKAGE/app"
WANT_IA=""; SHORTCUT=1; QUIET=0
for arg in "$@"; do
  case "$arg" in
    --ia) WANT_IA=1 ;; --no-ia) WANT_IA=0 ;; --no-shortcut) SHORTCUT=0 ;; --quiet) QUIET=1 ;;
  esac
done
if [ "$(uname)" = "Darwin" ]; then ROOT="$HOME/Library/Application Support/AquaMetric"
else ROOT="${XDG_DATA_HOME:-$HOME/.local/share}/AquaMetric"; fi
APP="$ROOT/app"; VENV="$ROOT/venv"
step() { printf '\n==> %s\n' "$1"; }

step "Recherche de Python 3.10 ou plus récent"
PY=""
for c in python3.12 python3.11 python3.13 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info[:2] >= (3, 10) else 1)'; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  if command -v brew >/dev/null 2>&1; then step "Installation de Python 3.12 (Homebrew)"; brew install python@3.12; PY=python3.12
  else
    echo "Python 3.10+ introuvable. Installez Python 3.12 depuis https://www.python.org/downloads/macos/ puis relancez l'installeur."
    [ "$(uname)" = "Darwin" ] && open "https://www.python.org/downloads/macos/" || true
    exit 1
  fi
fi
echo "Python trouvé : $PY"

step "Copie de l'application dans $APP"
mkdir -p "$ROOT"; rm -rf "$APP"; cp -R "$SOURCE" "$APP"

step "Environnement Python dédié"
[ -x "$VENV/bin/python" ] || "$PY" -m venv "$VENV"
VPY="$VENV/bin/python"
"$VPY" -m pip install --upgrade pip --disable-pip-version-check -q

step "Installation des dépendances (quelques minutes la première fois)"
"$VPY" -m pip install -r "$APP/requirements.txt" --disable-pip-version-check
"$VPY" -m pip install --no-deps "rapidocr-onnxruntime==1.4.4" --disable-pip-version-check -q

if [ -z "$WANT_IA" ] && [ "$QUIET" = 0 ]; then
  read -r -p "Installer le module IA avancé (détection YOLO des joueuses, ~2 Go) ? (O/N) " answer
  case "$answer" in [oOyY]*) WANT_IA=1 ;; *) WANT_IA=0 ;; esac
fi
if [ "${WANT_IA:-0}" = 1 ]; then
  step "Module IA avancé (ultralytics / YOLO)"
  if "$VPY" -m pip install "ultralytics>=8.2,<9" --disable-pip-version-check; then
    mkdir -p "$ROOT/models"
    "$VPY" "$APP/aquametric_local.py" --set "yolo_model=$ROOT/models/yolov8n.pt"
  else echo "Module IA non installé : la détection par couleur des bonnets reste utilisée."; fi
fi

if ! command -v tesseract >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1 && [ "$QUIET" = 0 ]; then step "Lecture des numéros de bonnet : Tesseract OCR"; brew install tesseract || true
  else echo "Facultatif : installez Tesseract OCR (brew install tesseract) pour lire les numéros de bonnet."; fi
fi

HAS_WINDOW=0
if [ "$(uname)" = "Darwin" ]; then
  step "Fenêtre AquaMetric (application dans sa propre fenêtre)"
  if "$VPY" -m pip install "pywebview>=5.3,<7" --disable-pip-version-check -q && "$VPY" -c "import webview" >/dev/null 2>&1; then
    HAS_WINDOW=1; echo "AquaMetric s'ouvrira dans sa propre fenêtre."
  else echo "Fenêtre native indisponible : AquaMetric s'ouvrira dans Chrome / Edge (fenêtre sans onglets) ou le navigateur."; fi
fi

step "Vérification"
(cd "$APP" && "$VPY" -c "import fastapi, sqlalchemy, cv2, numpy, uvicorn; print('Dépendances OK')")

if [ "$SHORTCUT" = 1 ]; then
  step "Lanceur « AquaMetric »"
  LAUNCHER_BODY="#!/usr/bin/env bash
cd \"$APP\" && exec \"$VPY\" \"$APP/aquametric_local.py\""
  if [ "$(uname)" = "Darwin" ] && [ "$HAS_WINDOW" = 1 ]; then
    # Vraie application macOS : AquaMetric.app (dans Applications et sur le Bureau), sans Terminal.
    BUNDLE="$HOME/Applications/AquaMetric.app"
    rm -rf "$BUNDLE"; mkdir -p "$BUNDLE/Contents/MacOS" "$BUNDLE/Contents/Resources"
    printf '#!/usr/bin/env bash\ncd "%s" && exec "%s" "%s/aquametric_local.py" >> "%s/aquametric.log" 2>&1\n' \
      "$APP" "$VPY" "$APP" "$ROOT" > "$BUNDLE/Contents/MacOS/AquaMetric"
    chmod +x "$BUNDLE/Contents/MacOS/AquaMetric"
    cat > "$BUNDLE/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>AquaMetric</string>
  <key>CFBundleDisplayName</key><string>AquaMetric</string>
  <key>CFBundleIdentifier</key><string>fr.aquametric.local</string>
  <key>CFBundleExecutable</key><string>AquaMetric</string>
  <key>CFBundleIconFile</key><string>AquaMetric</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
    ICON_SRC="$APP/static/icons/icon-1024.png"
    if [ -f "$ICON_SRC" ] && command -v iconutil >/dev/null 2>&1; then
      ICONSET="$(mktemp -d)/AquaMetric.iconset"; mkdir -p "$ICONSET"
      for s in 16 32 128 256 512; do
        sips -z "$s" "$s" "$ICON_SRC" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null 2>&1 || true
        sips -z "$((s * 2))" "$((s * 2))" "$ICON_SRC" --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null 2>&1 || true
      done
      iconutil -c icns "$ICONSET" -o "$BUNDLE/Contents/Resources/AquaMetric.icns" >/dev/null 2>&1 || true
    fi
    rm -f "$HOME/Applications/AquaMetric.command" "$HOME/Desktop/AquaMetric.command"
    ln -sfn "$BUNDLE" "$HOME/Desktop/AquaMetric.app"
  elif [ "$(uname)" = "Darwin" ]; then
    mkdir -p "$HOME/Applications"
    for target in "$HOME/Applications/AquaMetric.command" "$HOME/Desktop/AquaMetric.command"; do
      printf '%s\n' "$LAUNCHER_BODY" > "$target"; chmod +x "$target"
    done
  else
    mkdir -p "$HOME/.local/share/applications"
    printf '%s\n' "$LAUNCHER_BODY" > "$ROOT/aquametric.sh"; chmod +x "$ROOT/aquametric.sh"
    printf '[Desktop Entry]\nType=Application\nName=AquaMetric\nExec="%s"\nIcon=%s\nTerminal=true\n' "$ROOT/aquametric.sh" "$APP/static/icons/icon-512.png" \
      > "$HOME/.local/share/applications/aquametric.desktop"
  fi
fi

printf '\nAquaMetric est installé. Ouvrez « AquaMetric » (Bureau ou dossier Applications) : l'"'"'application s'"'"'ouvre dans sa propre fenêtre.\n'
echo "Données : $ROOT"
