# Installation d'AquaMetric en local sur Windows.
# Copie l'application dans %LOCALAPPDATA%\AquaMetric\app, crée un environnement Python dédié,
# installe les dépendances, puis crée les raccourcis « AquaMetric » (Bureau + menu Démarrer).
# Les données (base, vidéos, résultats) restent dans %LOCALAPPDATA%\AquaMetric et ne sont jamais
# effacées par une mise à jour.
param(
  [switch]$IA,          # installe aussi le module IA avancé (YOLO, ~2 Go)
  [switch]$NoIA,        # ne pose pas la question
  [switch]$NoShortcut,  # pour les tests automatiques
  [switch]$Quiet
)
$ErrorActionPreference = "Stop"
$Package = Split-Path -Parent $PSScriptRoot
$Source = Join-Path $Package "app"
$Root = Join-Path $env:LOCALAPPDATA "AquaMetric"
$AppDir = Join-Path $Root "app"
$Venv = Join-Path $Root "venv"

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

function Find-Python {
  $candidates = @(@("py", "-3.12"), @("py", "-3.11"), @("py", "-3.13"), @("py", "-3"), @("python"), @("python3"))
  foreach ($c in $candidates) {
    try {
      $exe = $c[0]; $extra = @(); if ($c.Length -gt 1) { $extra = $c[1..($c.Length - 1)] }
      $ok = & $exe @extra -c "import sys; print(int(sys.version_info[:2] >= (3, 10)))" 2>$null
      if ($LASTEXITCODE -eq 0 -and "$ok".Trim() -eq "1") { return ,$c }
    } catch { }
  }
  return $null
}

Step "Recherche de Python 3.10 ou plus récent"
$py = Find-Python
if (-not $py) {
  if (Get-Command winget -ErrorAction SilentlyContinue) {
    Step "Installation de Python 3.12 (winget)"
    winget install --id Python.Python.3.12 -e --silent --accept-package-agreements --accept-source-agreements
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
    $py = Find-Python
  }
  if (-not $py) {
    Write-Host "Python est introuvable. Installez Python 3.12 depuis https://www.python.org/downloads/ (cocher « Add python.exe to PATH »), puis relancez cet installeur." -ForegroundColor Yellow
    Start-Process "https://www.python.org/downloads/windows/"
    exit 1
  }
}
$pyExe = $py[0]; $pyArgs = @(); if ($py.Length -gt 1) { $pyArgs = $py[1..($py.Length - 1)] }
Write-Host "Python trouvé : $($py -join ' ')"

Step "Copie de l'application dans $AppDir"
New-Item -ItemType Directory -Force -Path $Root | Out-Null
if (Test-Path $AppDir) { Remove-Item -Recurse -Force $AppDir }
Copy-Item -Recurse -Force $Source $AppDir

Step "Environnement Python dédié"
if (-not (Test-Path (Join-Path $Venv "Scripts\python.exe"))) { & $pyExe @pyArgs -m venv $Venv }
$vpy = Join-Path $Venv "Scripts\python.exe"
& $vpy -m pip install --upgrade pip --disable-pip-version-check -q
if ($LASTEXITCODE -ne 0) { throw "pip indisponible" }

Step "Installation des dépendances (quelques minutes la première fois)"
& $vpy -m pip install -r (Join-Path $AppDir "requirements.txt") --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { throw "Échec de l'installation des dépendances" }
& $vpy -m pip install --no-deps "rapidocr-onnxruntime==1.4.4" --disable-pip-version-check -q

$wantIA = $IA.IsPresent
if (-not $IA -and -not $NoIA -and -not $Quiet) {
  $answer = Read-Host "Installer le module IA avancé (détection YOLO des joueuses, ~2 Go, recommandé avec une carte graphique) ? (O/N)"
  $wantIA = $answer -match '^[oOyY]'
}
if ($wantIA) {
  Step "Module IA avancé (ultralytics / YOLO)"
  & $vpy -m pip install "ultralytics>=8.2,<9" --disable-pip-version-check
  if ($LASTEXITCODE -eq 0) {
    New-Item -ItemType Directory -Force -Path (Join-Path $Root "models") | Out-Null
    & $vpy (Join-Path $AppDir "aquametric_local.py") --set ("yolo_model=" + (Join-Path $Root "models\yolov8n.pt"))
  } else { Write-Host "Module IA non installé : la détection par couleur des bonnets reste utilisée." -ForegroundColor Yellow }
}

if (-not (Get-Command tesseract -ErrorAction SilentlyContinue) -and -not (Test-Path "C:\Program Files\Tesseract-OCR\tesseract.exe")) {
  if ((Get-Command winget -ErrorAction SilentlyContinue) -and -not $Quiet) {
    Step "Lecture des numéros de bonnet : installation de Tesseract OCR (winget)"
    try { winget install --id UB-Mannheim.TesseractOCR -e --silent --accept-package-agreements --accept-source-agreements } catch { }
  } else {
    Write-Host "Facultatif : installez Tesseract OCR (https://github.com/UB-Mannheim/tesseract/wiki) pour lire les numéros de bonnet." -ForegroundColor Yellow
  }
}

Step "Fenêtre AquaMetric (application dans sa propre fenêtre)"
$hasWindow = $false
try {
  & $vpy -m pip install "pywebview>=5.3,<7" --disable-pip-version-check -q
  if ($LASTEXITCODE -eq 0) {
    & $vpy -c "import webview" 2>$null
    $hasWindow = ($LASTEXITCODE -eq 0)
  }
} catch { $hasWindow = $false }
if ($hasWindow) { Write-Host "AquaMetric s'ouvrira dans sa propre fenêtre." }
else { Write-Host "Fenêtre native indisponible : AquaMetric s'ouvrira dans une fenêtre Edge sans onglets." -ForegroundColor Yellow }

Step "Vérification"
Push-Location $AppDir
& $vpy -c "import fastapi, sqlalchemy, cv2, numpy, uvicorn; print('Dépendances OK')"
$code = $LASTEXITCODE
Pop-Location
if ($code -ne 0) { throw "Vérification des dépendances en échec" }

if (-not $NoShortcut) {
  Step "Raccourcis « AquaMetric »"
  $shell = New-Object -ComObject WScript.Shell
  $targets = @([Environment]::GetFolderPath("Desktop"), (Join-Path ([Environment]::GetFolderPath("StartMenu")) "Programs"))
  foreach ($dir in $targets) {
    $lnk = $shell.CreateShortcut((Join-Path $dir "AquaMetric.lnk"))
    # Avec la fenêtre native, pythonw.exe évite la fenêtre noire : fermer AquaMetric arrête tout.
    $launcher = $vpy
    if ($hasWindow -and (Test-Path (Join-Path $Venv "Scripts\pythonw.exe"))) { $launcher = Join-Path $Venv "Scripts\pythonw.exe" }
    $lnk.TargetPath = $launcher
    $lnk.Arguments = '"' + (Join-Path $AppDir "aquametric_local.py") + '"'
    $lnk.WorkingDirectory = $AppDir
    $icon = Join-Path $AppDir "static\icons\aquametric.ico"
    if (Test-Path $icon) { $lnk.IconLocation = $icon }
    $lnk.Description = "AquaMetric — analyse de water-polo en local"
    $lnk.Save()
  }
}

Write-Host "`nAquaMetric est installé. Double-cliquez sur « AquaMetric » (Bureau ou menu Démarrer) :" -ForegroundColor Green
Write-Host "AquaMetric s'ouvre dans sa propre fenêtre ; la fermer arrête AquaMetric."
Write-Host "Données : $Root"
