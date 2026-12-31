# Cómo funciona

```text
Volante USB
  -> servicio lector            lector/lector.cpp
  -> UDP 127.0.0.1:8460
  -> programa                   programa.py y volante.py
  -> driver volante o mando     driver/volante.c o driver/mando/mando.c
  -> juego
```

- **Lector:** lee el volante con la API `RacingWheel` de Windows. Es un servicio porque Windows solo da esos datos a un programa normal si su ventana está delante, y al jugar no lo está.
- **Programa:** traduce los datos, aplica los ajustes y los envía al driver elegido.
- **Drivers:** funcionan en modo usuario (UMDF 2), no dentro del núcleo de Windows.

| Driver | Identificador | Lo que ve el juego |
|---|---|---|
| `volante` | `Root\VolantePC` | Volante HID (1209:0001) con 3 ejes, 16 botones y cruceta |
| `mando` | `Root\VolantePCMando` | Mando de Xbox 360 |

El programa solo se comunica dentro del PC. La página del asistente está en `http://127.0.0.1:8458` y rechaza peticiones de otras webs.

## Archivos

| Archivo | Para qué sirve |
|---|---|
| `programa.py` | Ventana del programa |
| `volante.py` | Lectura, aprendizaje, ajustes y envío al driver |
| `asistente.html` | Página para aprender los controles |
| `prueba.py` | Prueba automática con un volante simulado |
| `crear-exe.ps1` | Crea el `.exe` |
| `driver/` | Los dos drivers y sus scripts |
| `lector/` | El servicio lector |

## Probar sin volante

En una ventana:

```powershell
python volante.py --sim --no-browser
```

Y en otra:

```powershell
python prueba.py
```

Si todo va bien, termina con `TODO OK`. No prueba los drivers ni los juegos.
