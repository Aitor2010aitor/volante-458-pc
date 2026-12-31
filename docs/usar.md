# Usar el programa

## La primera vez

Pulsa **Aprender controles**. Se abre una página que te pide girar, pisar y pulsar cada cosa. Si un botón no existe en tu volante, sáltalo.

## Cómo lo ven los juegos

| Modo | Cuándo usarlo |
|---|---|
| Volante genérico | El juego admite volantes o joysticks |
| Mando de Xbox | El juego no detecta el volante genérico |

Al cambiar de modo, Windows puede pedirte permiso. Si el juego estaba abierto y no nota el cambio, reinícialo.

## Ajustes

**Volante**

- **Grados para girar a tope:** con menos grados, el coche gira más moviendo menos el volante.
- **Zona muerta del centro:** súbela si el coche se va solo con el volante suelto.
- **Suavidad en el centro:** hace más finos los movimientos pequeños.
- **Grados reales del volante:** el giro de tope a tope.
- **Poner aquí el centro:** suelta el volante y púlsalo si el centro está desviado.

**Pedales**

- **Empieza a contar en** y **Llega a tope en:** la parte del recorrido que cuenta.
- **Suavidad al principio:** hace el pedal menos brusco.

**Botones:** elige qué botón recibe el juego con cada uno del volante.

## Dónde se guarda

Todo se guarda solo en `%APPDATA%\Volante PC` y se recupera al abrir el programa:

- `ajustes.json`: el modo elegido (volante o mando), si estaba activado, los pedales, el giro y los botones.
- `mapa.json`: los controles aprendidos y el centro.

Para empezar de cero, cierra el programa y borra esa carpeta.

## Bus Simulator 27

1. En el programa, elige **Volante genérico**.
2. En los ajustes de volante del juego, pon **Activar ejes fusionados** en **No**. Con esa opción activada, el juego trata el acelerador y el freno como un solo eje y no deja configurar el freno.
3. Asigna cada control moviéndolo:

| Control | Eje |
|---|---|
| Giro | Axis 1 |
| Acelerador | Axis 2 |
| Freno | Axis 3 |

## Comprobar que todo llega

El programa muestra lo que Windows entrega al juego. Al soltar un pedal, debe volver a 0 %.
