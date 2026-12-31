# Crea exe\VolantePC.exe. Necesita Python 3.12 o posterior.
$ErrorActionPreference = 'Stop'
$py = "$PSScriptRoot\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { python -m venv "$PSScriptRoot\.venv" }
& $py -m pip install -q --disable-pip-version-check pyinstaller -r "$PSScriptRoot\requirements.txt"
if ($LASTEXITCODE) { throw 'No se han podido instalar las dependencias' }
& $py -m PyInstaller --noconfirm --log-level WARN --onefile --windowed --name VolantePC `
    --add-data "$PSScriptRoot\asistente.html;." --distpath "$PSScriptRoot\exe" `
    --workpath "$PSScriptRoot\build" --specpath "$PSScriptRoot\build" "$PSScriptRoot\programa.py"
if ($LASTEXITCODE) { throw 'No se ha podido crear el exe' }
Get-Item "$PSScriptRoot\exe\VolantePC.exe"
