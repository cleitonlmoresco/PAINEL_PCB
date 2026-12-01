# Gera dist\AnotadorPad.exe com PyInstaller (Windows)
# Uso:  powershell -ExecutionPolicy Bypass -File build_exe.ps1
#       powershell -ExecutionPolicy Bypass -File build_exe.ps1 -DistDir dist_novo -WorkDir build_novo
param(
  [string]$DistDir = 'dist',
  [string]$WorkDir = 'build'
)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

Write-Host "Instalando dependencias..." -ForegroundColor Cyan
py -3.11 -m pip install -q -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar dependencias" }

py -3.11 -m pip install -q --upgrade pyinstaller
if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar PyInstaller" }

# Pacotes opcionais de treino (torch/ultralytics) NAO entram no EXE:
# sao detectados em runtime via try/except e so pesariam o binario.
$excluir = @(
  'torch','torchvision','torchaudio','ultralytics','loralib',
  'matplotlib','pandas','scipy','sympy','networkx',
  'IPython','jupyter','notebook','nbformat','nbconvert',
  'PyQt5','PyQt6','PySide2','PySide6',
  'tensorflow','keras','transformers','numba','llvmlite'
) | ForEach-Object { "--exclude-module"; $_ }

Write-Host "Compilando executavel em $DistDir ..." -ForegroundColor Cyan
py -3.11 -m PyInstaller `
  --noconfirm --clean --onefile `
  --name AnotadorPad `
  --paths . `
  --distpath $DistDir `
  --workpath $WorkDir `
  --specpath $WorkDir `
  $excluir `
  --hidden-import detector_anomalias `
  --hidden-import anomalias_modulo `
  --hidden-import core.dataset `
  --hidden-import core.detector_ia `
  --hidden-import core.detector_smart `
  --hidden-import core.datasheet `
  --hidden-import core.imgio `
  --hidden-import core.units `
  --hidden-import core.prefs `
  --hidden-import core.report `
  --hidden-import core.transform `
  --hidden-import core.align_silhueta `
  --hidden-import core.state_manager `
  --hidden-import core.active_learning `
  --hidden-import core.kicad `
  --hidden-import core.dialogs `
  --hidden-import core.diff_viewer `
  --hidden-import core.plugin_system `
  --hidden-import tkinter `
  --hidden-import tkinter.filedialog `
  --hidden-import tkinter.messagebox `
  main.py

if ($LASTEXITCODE -eq 0) {
  $exe = Join-Path $PSScriptRoot (Join-Path $DistDir 'AnotadorPad.exe')
  $mb = [math]::Round((Get-Item $exe).Length / 1MB, 1)
  Write-Host ""
  Write-Host "OK! Executavel em: $exe ($mb MB)" -ForegroundColor Green
} else {
  throw "Falha no build"
}
