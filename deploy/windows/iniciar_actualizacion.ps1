$ErrorActionPreference = "Stop"

$repoDir      = "C:\sgcub"
$scriptInRepo = "deploy/windows/actualizar_sgcub.ps1"
$updateScript = "C:\tools\actualizar_sgcub.ps1"
$logFile      = "C:\tools\update_sgcub.log"

function Log($msg) {
    Add-Content -Path $logFile -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') - $msg"
}

Set-Location $repoDir
git fetch origin main --quiet

if ($LASTEXITCODE -ne 0) {
    Log "No se pudo consultar el repositorio: se usa el script de actualización que ya estaba."
} else {
    $temporary = "$updateScript.tmp"
    cmd.exe /c "git show origin/main:$scriptInRepo > `"$temporary`""
    if ($LASTEXITCODE -eq 0 -and (Test-Path $temporary) -and (Get-Item $temporary).Length -gt 0) {
        Move-Item -Path $temporary -Destination $updateScript -Force
    } else {
        if (Test-Path $temporary) {
            Remove-Item -Path $temporary -Force
        }
        Log "No se pudo obtener la última versión del script de actualización: se usa la que ya estaba."
    }
}

& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $updateScript
exit $LASTEXITCODE
