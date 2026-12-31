param([Parameter(Mandatory)][string]$Tools)
$ErrorActionPreference = 'Stop'
$v='10.0.28000.0'; $s="$Tools\microsoft.windows.sdk.cpp\c\Include\$v"; $l="$Tools\microsoft.windows.sdk.cpp.x64\c"
$vs = & "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -property installationPath
$vc = (Get-ChildItem "$vs\VC\Tools\MSVC" | Sort-Object Name | Select-Object -Last 1).FullName
& "$vc\bin\Hostx64\x64\cl.exe" /nologo /W3 /O2 /MT /EHsc /std:c++17 "/I$vc\include" "/I$s\ucrt" "/I$s\shared" "/I$s\um" "/I$s\winrt" "/I$s\cppwinrt" "/Fo$PSScriptRoot\lector.obj" "/Fe$PSScriptRoot\lector.exe" "$PSScriptRoot\lector.cpp" /link "/LIBPATH:$vc\lib\x64" "/LIBPATH:$l\um\x64" "/LIBPATH:$l\ucrt\x64" WindowsApp.lib ws2_32.lib advapi32.lib
if ($LASTEXITCODE) { throw 'no compila' }
Remove-Item "$PSScriptRoot\lector.obj"
