$logFile  = "C:\tools\update_sgcub.log"
$services = "sgcub-backend", "sgcub-qcluster"

function Log($msg) {
    try {
        Add-Content -Path $logFile -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') - $msg"
    } catch {}
}

Start-Sleep -Seconds 3

Log "Reinicio pedido desde Configuración para aplicar variables del .env. Reiniciando servicios de backend..."
try {
    Restart-Service -Name $services -Force -ErrorAction Stop
} catch {
    Log "El reinicio falló: $_"
}

foreach ($service in $services) {
    if ((Get-Service -Name $service).Status -ne "Running") {
        Log "$service no quedó iniciado: se inicia de nuevo."
        try {
            Start-Service -Name $service -ErrorAction Stop
        } catch {
            Log "No se pudo iniciar ${service}: $_"
        }
    }
}

Log "Reinicio de servicios terminado."
