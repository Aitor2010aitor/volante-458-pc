# Compila un driver y prepara su paquete: 'volante' (joystick) o 'mando' (mando de Xbox).
param([Parameter(Mandatory)][string]$Tools, [ValidateSet('volante', 'mando')][string]$Nombre = 'volante')
$ErrorActionPreference = 'Stop'
$ver = '10.0.28000.0'
$umdf = '2.15'
$sdk = "$Tools\microsoft.windows.sdk.cpp\c"
$lib = "$Tools\microsoft.windows.sdk.cpp.x64\c"
$wdk = "$Tools\microsoft.windows.wdk.x64\c"
$vs = & "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -property installationPath
$vc = (Get-ChildItem "$vs\VC\Tools\MSVC" | Sort-Object Name | Select-Object -Last 1).FullName
$bin = "$vc\bin\Hostx64\x64"
$src = if ($Nombre -eq 'mando') { "$PSScriptRoot\mando" } else { $PSScriptRoot }
$out = "$src\paquete"
$obj = "$src\obj"
New-Item -ItemType Directory -Force $out, $obj | Out-Null

$inc = @("$wdk\Include\wdf\umdf\$umdf", "$vc\include", "$sdk\Include\$ver\ucrt", "$sdk\Include\$ver\shared",
         "$sdk\Include\$ver\um", "$wdk\Include\$ver\shared", "$wdk\Include\$ver\um", "$wdk\Include\$ver\km") |
    ForEach-Object { "/I$_" }
& "$bin\cl.exe" /nologo /c /W4 /WX /wd4201 /wd4324 /O2 /MT /GS /guard:cf /DUNICODE /D_UNICODE /D_AMD64_ /DWIN32_LEAN_AND_MEAN `
    /D_WIN32_WINNT=0x0A00 /DUMDF_VERSION_MAJOR=2 /DUMDF_VERSION_MINOR=15 /DUMDF_DRIVER $inc "/Fo$obj\$Nombre.obj" "$src\$Nombre.c"
if ($LASTEXITCODE) { throw 'cl ha fallado' }

& "$bin\link.exe" /nologo /DLL /MACHINE:X64 /SUBSYSTEM:WINDOWS /DYNAMICBASE /NXCOMPAT /guard:cf `
    "/OUT:$out\$Nombre.dll" "/IMPLIB:$obj\$Nombre.lib" "$obj\$Nombre.obj" `
    "/LIBPATH:$wdk\Lib\wdf\umdf\x64\$umdf" "/LIBPATH:$lib\um\x64" "/LIBPATH:$lib\ucrt\x64" "/LIBPATH:$vc\lib\x64" `
    WdfDriverStubUm.lib ntdll.lib kernel32.lib
if ($LASTEXITCODE) { throw 'link ha fallado' }

Copy-Item "$src\$Nombre.inf" $out -Force
& "$wdk\tools\$ver\x64\infverif.exe" /v "$out\$Nombre.inf"
if ($LASTEXITCODE) { throw 'El INF no es valido' }
Remove-Item "$out\$Nombre.cat" -ErrorAction SilentlyContinue
& "$wdk\bin\$ver\x86\Inf2Cat.exe" /driver:$out /os:10_X64 /uselocaltime
if ($LASTEXITCODE) { throw 'Inf2Cat ha fallado' }
Get-ChildItem $out
