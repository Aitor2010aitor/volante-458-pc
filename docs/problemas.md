# Problemas frecuentes

**«El driver no está instalado»**
Falta el driver del modo elegido. Son dos, `volante` y `mando`. Mira [instalar](instalar.md).

**«El servicio lector no responde»**
Comprueba en Servicios de Windows que `Volante PC (lector)` está en ejecución.

**«No encuentro el volante»**
Revisa el cable USB y prueba otro puerto.

**El juego no detecta el volante**
Cambia de modo en el programa y reinicia el juego.

**El juego cree que el freno y el acelerador son lo mismo**
Busca en el juego una opción de ejes fusionados o combinados y desactívala.

**El bus frena al soltar el acelerador**
Mira el freno en el programa mientras sueltas el acelerador:

- Si marca **0 %**, el volante no está frenando: lo hace el juego. En Bus Simulator 27 prueba a apagar el retardador (tecla M por defecto, según las listas de controles). Los buses eléctricos también pueden frenar al recuperar energía.
- Si marca **más de 0 %**, sube **Empieza a contar en** del freno, en la pestaña Pedales.

**El volante deja de funcionar al cerrar el programa**
Es normal: el programa tiene que estar abierto mientras juegas.

**Windows avisa al abrir el `.exe`**
El `.exe` no está firmado. Si prefieres no usarlo, ejecuta el programa con Python o créalo tú con `crear-exe.ps1`.
