# Instalar y desinstalar

El driver aún no tiene firma pública. Por eso se compila y se firma en tu propio PC.

## 1. Herramientas

- **Visual Studio Build Tools** con las herramientas de C++ para x64.
- Tres paquetes de NuGet de Microsoft, versión **10.0.28000.3231**:
  - [Microsoft.Windows.SDK.CPP](https://www.nuget.org/packages/Microsoft.Windows.SDK.CPP)
  - [Microsoft.Windows.SDK.CPP.x64](https://www.nuget.org/packages/Microsoft.Windows.SDK.CPP.x64)
  - [Microsoft.Windows.WDK.x64](https://www.nuget.org/packages/Microsoft.Windows.WDK.x64)

Un paquete de NuGet es un `.zip` con otro nombre. Extrae cada uno en su carpeta, dentro de una carpeta común:

```text
C:\herramientas\
  microsoft.windows.sdk.cpp\
  microsoft.windows.sdk.cpp.x64\
  microsoft.windows.wdk.x64\
```

## 2. Compilar

En PowerShell, desde la carpeta del proyecto. Si Windows no te deja ejecutar scripts, escribe antes `Set-ExecutionPolicy -Scope Process Bypass`, que solo vale para esa ventana.

```powershell
.\driver\compilar.ps1 -Tools C:\herramientas -Nombre volante
.\driver\compilar.ps1 -Tools C:\herramientas -Nombre mando
.\lector\compilar.ps1 -Tools C:\herramientas
```

## 3. Instalar los drivers

En PowerShell **como administrador**:

```powershell
.\driver\instalar.ps1 -Tools C:\herramientas -Nombre volante
.\driver\instalar.ps1 -Tools C:\herramientas -Nombre mando
```

El resultado queda en `driver\instalar.log` y `driver\mando\instalar.log`. Si algo falla, aparece una línea que empieza por `ERROR`.

**Qué cambia en tu PC:** cada instalación crea un certificado y lo añade a los certificados de confianza de Windows. La clave privada se borra al terminar, para que nadie pueda firmar nada más con él.

## 4. Instalar el lector

1. Conecta el volante y abre el programa.
2. En PowerShell **como administrador**, ejecuta esto y mueve el volante mientras trabaja:

```powershell
.\lector\instalar.ps1
```

Crea el servicio `VolantePCLector`, que arranca con Windows. Primero prueba con una cuenta de pocos permisos y, si con ella no llegan datos, usa la del sistema.

## Crear el `.exe`

```powershell
.\crear-exe.ps1
```

## Desinstalar

Cierra el programa y los juegos. En PowerShell **como administrador**:

```powershell
.\driver\desinstalar.ps1
```

Quita los dos drivers, sus certificados y el servicio. Después puedes borrar la carpeta del proyecto y la configuración, que está en `%APPDATA%\Volante PC`.

**No subas ni compartas los archivos `instalar.log`:** llevan el nombre de tu usuario y de tu PC. Git ya los ignora.
