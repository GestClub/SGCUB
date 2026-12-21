$ErrorActionPreference = "Stop"

$repoDir     = "C:\sgcub"
$pyExe       = "C:\sgcub\Backend\venv\Scripts\python.exe"
$pipExe      = "C:\sgcub\Backend\venv\Scripts\pip.exe"
$logFile     = "C:\tools\update_sgcub.log"
$toolsScript = "C:\sgcub\deploy\windows\actualizar_herramientas.ps1"

function Log($msg) {
    Add-Content -Path $logFile -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') - $msg"
}

function Update-Code($local, $remote) {
    Log "Nueva versión detectada ($local -> $remote). Iniciando actualización..."

    $changedFiles = git diff --name-only HEAD origin/main

    # Backup preventivo antes de tocar código o base de datos
    Log "Generando backup preventivo..."
    & $pyExe "C:\sgcub\Backend\manage.py" backup
    if ($LASTEXITCODE -ne 0) {
        Log "El backup preventivo falló: se cancela la actualización."
        return
    }

    git pull origin main --ff-only

    # ¿Cambió algo del Backend?
    if ($changedFiles -match "^Backend/") {
        if ($changedFiles -match "^Backend/requirements\.txt$") {
            Log "Instalando dependencias de Python..."
            & $pipExe install -r "C:\sgcub\Backend\requirements.txt"
        }
        Log "Aplicando migraciones y estáticos..."
        & $pyExe "C:\sgcub\Backend\manage.py" migrate --noinput
        & $pyExe "C:\sgcub\Backend\manage.py" collectstatic --noinput

        Log "Reiniciando servicios de backend..."
        Restart-Service sgcub-backend, sgcub-qcluster
    }

    # ¿Cambió algo del Frontend? (mantiene actualizado el fallback offline en http://localhost:8080)
    if ($changedFiles -match "^Frontend/SGCUB/") {
        Set-Location "C:\sgcub\Frontend\SGCUB"
        if ($changedFiles -match "^Frontend/SGCUB/package(-lock)?\.json$") {
            Log "Instalando dependencias de Node..."
            npm ci
        }
        Log "Compilando frontend offline..."
        $env:VITE_API_URL = "http://localhost:8080/api/"
        npm run build
        Remove-Item Env:VITE_API_URL -ErrorAction SilentlyContinue
        Set-Location $repoDir
    }

    Log "Actualización completada."
}

Set-Location $repoDir
git fetch origin main --quiet

$local  = git rev-parse HEAD
$remote = git rev-parse origin/main

if ($local -ne $remote) {
    Update-Code $local $remote
}

if (Test-Path $toolsScript) {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $toolsScript
}
