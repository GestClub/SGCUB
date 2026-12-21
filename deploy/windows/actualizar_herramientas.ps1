$ErrorActionPreference = "Stop"

$toolsDir     = "C:\tools"
$manifestFile = Join-Path $PSScriptRoot "tools.json"
$logFile      = Join-Path $toolsDir "update_sgcub.log"
$statusFile   = Join-Path $toolsDir "tools_status.json"
$caddyExe     = Join-Path $toolsDir "caddy.exe"
$caddyBackup  = Join-Path $toolsDir "caddy.exe.bak"
$caddyConfig  = Join-Path $toolsDir "Caddyfile"
$nssmExe      = Join-Path $toolsDir "nssm.exe"
$caddyService = "sgcub-caddy"
$caddyPort    = 8080
$launcherName = "iniciar_actualizacion.ps1"

function Log($msg) {
    Add-Content -Path $logFile -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') - $msg"
}

function Format-Timestamp($date) {
    return $date.ToString("yyyy-MM-ddTHH:mm:sszzz")
}

function Get-CaddyVersion {
    if (-not (Test-Path $caddyExe)) {
        return $null
    }
    try {
        $output = & $caddyExe version | Out-String
    } catch {
        return $null
    }
    $match = [regex]::Match($output, "v(\d+\.\d+\.\d+)")
    if ($match.Success) {
        return $match.Groups[1].Value
    }
    return $null
}

function Get-NssmVersion {
    if (-not (Test-Path $nssmExe)) {
        return $null
    }
    $version = (Get-Item $nssmExe).VersionInfo.ProductVersion
    if ($version) {
        return $version.Trim()
    }
    return $null
}

function Test-CaddyConfig($exe, $config) {
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $exe validate --config $config --adapter caddyfile 2>&1 | Out-Null
        return $LASTEXITCODE -eq 0
    } finally {
        $ErrorActionPreference = $previousPreference
    }
}

function Read-PreviousStatus {
    if (-not (Test-Path $statusFile)) {
        return $null
    }
    try {
        return Get-Content -Path $statusFile -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        return $null
    }
}

function Read-CaddyManifest {
    $manifest = Get-Content -Path $manifestFile -Raw -Encoding UTF8 | ConvertFrom-Json
    $version = [string]$manifest.caddy.version
    $hash = [string]$manifest.caddy.sha512
    if ($version -notmatch "^\d+\.\d+\.\d+$") {
        throw "tools.json no tiene una versión de Caddy válida."
    }
    if ($hash -notmatch "^[0-9a-fA-F]{128}$") {
        throw "tools.json no tiene un SHA-512 de Caddy válido."
    }
    return @{ Version = $version; Hash = $hash }
}

function Test-CaddyRunning {
    $running = (Get-Service -Name $caddyService).Status -eq "Running"
    $listening = Get-NetTCPConnection -LocalPort $caddyPort -State Listen -ErrorAction SilentlyContinue
    return $running -and [bool]$listening
}

function Wait-CaddyRunning {
    for ($attempt = 0; $attempt -lt 15; $attempt++) {
        Start-Sleep -Seconds 1
        if (Test-CaddyRunning) {
            Start-Sleep -Seconds 3
            return Test-CaddyRunning
        }
    }
    return $false
}

function Restore-Caddy {
    try {
        Stop-Service -Name $caddyService -Force -ErrorAction Stop
    } catch {}
    try {
        if (Test-Path $caddyBackup) {
            Copy-Item -Path $caddyBackup -Destination $caddyExe -Force
        }
        Start-Service -Name $caddyService -ErrorAction Stop
        Log "Se volvió a la versión anterior de Caddy."
    } catch {
        Log "No se pudo volver a la versión anterior de Caddy: $_"
    }
}

function Install-Caddy($version, $expectedHash) {
    $workDir = Join-Path $toolsDir "caddy_update"
    if (Test-Path $workDir) {
        Remove-Item -Path $workDir -Recurse -Force
    }
    New-Item -ItemType Directory -Path $workDir | Out-Null
    try {
        $zipPath = Join-Path $workDir "caddy.zip"
        $url = "https://github.com/caddyserver/caddy/releases/download/v$version/caddy_${version}_windows_amd64.zip"
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $ProgressPreference = "SilentlyContinue"
        Invoke-WebRequest -Uri $url -OutFile $zipPath -UseBasicParsing -TimeoutSec 600

        $actualHash = (Get-FileHash -Path $zipPath -Algorithm SHA512).Hash
        if ($actualHash -ne $expectedHash) {
            throw "El SHA-512 de la descarga no coincide con el de tools.json."
        }

        Expand-Archive -Path $zipPath -DestinationPath $workDir -Force
        $newExe = Join-Path $workDir "caddy.exe"
        if (-not (Test-Path $newExe)) {
            throw "La descarga no trae caddy.exe."
        }

        if (-not (Test-CaddyConfig $newExe $caddyConfig)) {
            throw "La versión nueva no acepta el Caddyfile actual."
        }

        Stop-Service -Name $caddyService -Force
        try {
            if (Test-Path $caddyExe) {
                Copy-Item -Path $caddyExe -Destination $caddyBackup -Force
            }
            Copy-Item -Path $newExe -Destination $caddyExe -Force
            Start-Service -Name $caddyService
            if (-not (Wait-CaddyRunning)) {
                throw "Caddy $version no quedó iniciado."
            }
        } catch {
            Restore-Caddy
            throw
        }
    } finally {
        if (Test-Path $workDir) {
            Remove-Item -Path $workDir -Recurse -Force
        }
    }
}

function Test-SameContent($source, $target) {
    return (Test-Path $target) -and (Get-FileHash $source).Hash -eq (Get-FileHash $target).Hash
}

function Sync-CaddyConfig {
    $source = Join-Path $PSScriptRoot "Caddyfile"
    if (-not (Test-Path $source) -or (Test-SameContent $source $caddyConfig)) {
        return
    }
    if (-not (Test-CaddyConfig $caddyExe $source)) {
        Log "El Caddyfile nuevo no es válido: se mantiene la configuración anterior."
        return
    }
    Log "Actualizando la configuración de Caddy..."
    Copy-Item -Path $source -Destination $caddyConfig -Force
    Restart-Service -Name $caddyService
}

function Sync-Launcher {
    $source = Join-Path $PSScriptRoot $launcherName
    $target = Join-Path $toolsDir $launcherName
    if (-not (Test-Path $source)) {
        return
    }
    if (Test-SameContent $source $target) {
        return
    }
    Copy-Item -Path $source -Destination $target -Force
    Log "Se actualizó $target."
}

$previous = Read-PreviousStatus
$caddyUpdatedAt = $null
if ($previous) {
    $caddyUpdatedAt = $previous.caddy.updated_at
}
$expectedVersion = $null
$caddyError = $null

try {
    $manifest = Read-CaddyManifest
    $expectedVersion = $manifest.Version
    $installedVersion = Get-CaddyVersion
    if ($installedVersion -ne $expectedVersion) {
        Log "Actualizando Caddy de $installedVersion a $expectedVersion..."
        Install-Caddy $manifest.Version $manifest.Hash
        $caddyUpdatedAt = Format-Timestamp (Get-Date)
        Log "Caddy actualizado a $expectedVersion."
    }
} catch {
    $caddyError = "$_"
    Log "No se pudo actualizar Caddy: $caddyError"
}

try {
    Sync-CaddyConfig
} catch {
    Log "No se pudo actualizar la configuración de Caddy: $_"
}

try {
    Sync-Launcher
} catch {
    Log "No se pudo actualizar el lanzador de la actualización nocturna: $_"
}

$status = [ordered]@{
    checked_at = Format-Timestamp (Get-Date)
    caddy      = [ordered]@{
        installed  = Get-CaddyVersion
        expected   = $expectedVersion
        updated_at = $caddyUpdatedAt
        error      = $caddyError
    }
    nssm       = [ordered]@{
        installed = Get-NssmVersion
    }
}
$status | ConvertTo-Json -Depth 3 | Set-Content -Path $statusFile -Encoding UTF8
