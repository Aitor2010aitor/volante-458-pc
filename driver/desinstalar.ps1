# Quita el volante virtual, su driver y su certificado. Ejecutar como administrador.
$subject = 'CN=Volante PC (driver local)'
Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object { $_.HardwareID -contains 'Root\VolantePC' -or $_.HardwareID -contains 'Root\VolantePCMando' } |
    ForEach-Object { pnputil /remove-device $_.InstanceId }
Get-WindowsDriver -Online | Where-Object { (Split-Path $_.OriginalFileName -Leaf) -in 'volante.inf', 'mando.inf' -and $_.ProviderName -eq 'Volante PC' } |
    ForEach-Object { pnputil /delete-driver $_.Driver /uninstall }
foreach ($name in 'Root', 'TrustedPublisher') {
    Get-ChildItem "Cert:\LocalMachine\$name" | Where-Object Subject -eq $subject | Remove-Item
}
if (Get-Service VolantePCLector -ErrorAction SilentlyContinue) {
    Stop-Service VolantePCLector; sc.exe delete VolantePCLector
    Remove-Item "$env:ProgramFiles\Volante PC\lector.exe"
}
'Volante PC desinstalado.'
