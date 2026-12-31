# Firma el paquete con un certificado de este PC e instala el driver. Requiere administrador.
param([Parameter(Mandatory)][string]$Tools, [ValidateSet('volante', 'mando')][string]$Nombre = 'volante')
$ErrorActionPreference = 'Stop'
$src = if ($Nombre -eq 'mando') { "$PSScriptRoot\mando" } else { $PSScriptRoot }
$id = if ($Nombre -eq 'mando') { 'Root\VolantePCMando' } else { 'Root\VolantePC' }
$log = "$src\instalar.log"
$pkg = "$src\paquete"
$ver = '10.0.28000.0'
$subject = 'CN=Volante PC (driver local)'
Start-Transcript $log -Force | Out-Null
try {
    # Los anteriores se conservan: firman el otro driver. desinstalar.ps1 los quita todos.
    # Certificado nuevo, sin clave exportable; solo sirve para firmar codigo.
    $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject $subject -KeyExportPolicy NonExportable `
        -CertStoreLocation Cert:\LocalMachine\My -NotAfter (Get-Date).AddYears(10)
    try {
        foreach ($name in 'Root', 'TrustedPublisher') {
            $store = New-Object Security.Cryptography.X509Certificates.X509Store $name, 'LocalMachine'
            $store.Open('ReadWrite')
            $store.Add((New-Object Security.Cryptography.X509Certificates.X509Certificate2 (, $cert.RawData)))
            $store.Close()
        }
        $signtool = "$Tools\microsoft.windows.sdk.cpp\c\bin\$ver\x64\signtool.exe"
        & $signtool sign /sm /s My /sha1 $cert.Thumbprint /fd SHA256 "$pkg\$Nombre.cat"
        if ($LASTEXITCODE) { throw 'La firma ha fallado' }
    } finally {
        # La clave privada se borra siempre: nadie podra firmar nada mas con ella.
        Remove-Item "Cert:\LocalMachine\My\$($cert.Thumbprint)" -DeleteKey
    }

    $present = Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object { $_.HardwareID -contains $id }
    $devcon = "$Tools\microsoft.windows.wdk.x64\c\tools\$ver\x64\devcon.exe"
    $verb = if ($present) { 'update' } else { 'install' }
    & $devcon $verb "$pkg\$Nombre.inf" $id
    "devcon $verb -> $LASTEXITCODE"
    if ($LASTEXITCODE -eq 1) {
        # Un programa abierto retiene la version anterior: se reinicia solo el proceso de este driver.
        foreach ($p in Get-Process WUDFHost) {
            $dlls = $p.Modules.ModuleName
            if ($dlls -contains "$Nombre.dll") {
                "reinicio WUDFHost $($p.Id): $(($p.Modules | Where-Object FileName -match 'DriverStore').ModuleName -join ', ')"
                Stop-Process -Id $p.Id -Force
            }
        }
        Start-Sleep 3
        $dev = Get-PnpDevice -PresentOnly | Where-Object { $_.HardwareID -contains $id }
        "estado: $($dev.Status) $($dev.Problem)"
        if ($dev.Status -ne 'OK') { pnputil /restart-device $dev.InstanceId }
        Get-Process WUDFHost | ForEach-Object { $_.Modules } | Where-Object ModuleName -eq "$Nombre.dll" | ForEach-Object FileName
    }
} catch {
    "ERROR: $_"
} finally {
    Stop-Transcript | Out-Null
}
