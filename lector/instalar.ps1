# Instala nuestro servicio lector. Ejecutar como administrador, con volante.py abierto y moviendo el volante.
$ErrorActionPreference = 'Stop'
$name = 'VolantePCLector'; $dir = "$env:ProgramFiles\Volante PC"
Start-Transcript "$PSScriptRoot\instalar.log" -Force | Out-Null
function Get-Count { (Invoke-RestMethod http://127.0.0.1:8458/api/state).count }
try {
    if (Get-Service $name -ErrorAction SilentlyContinue) { Stop-Service $name; sc.exe delete $name; Start-Sleep 1 }
    New-Item -ItemType Directory -Force $dir | Out-Null
    Copy-Item "$PSScriptRoot\lector.exe" $dir -Force
    sc.exe create $name binPath= "`"$dir\lector.exe`"" start= auto DisplayName= "Volante PC (lector)"
    # Primero la cuenta con menos permisos; solo si no recibe datos, la del sistema.
    foreach ($account in 'NT AUTHORITY\LocalService', 'LocalSystem') {
        sc.exe config $name obj= $account password= '""'
        $before = Get-Count; Start-Service $name
        $end = (Get-Date).AddSeconds(20)
        do { Start-Sleep -Milliseconds 500; $got = (Get-Count) - $before } until ($got -gt 20 -or (Get-Date) -gt $end)
        "$account : $got lecturas"
        if ($got -gt 20) { break }
        Stop-Service $name
    }
    if ((Get-Service $name).Status -ne 'Running') { Start-Service $name }
} catch { "ERROR $_" } finally { Stop-Transcript | Out-Null }
