# Volante PC

Driver y programa para usar en Windows el volante **Thrustmaster Ferrari 458 Spider de Xbox**, que de fábrica no funciona como volante en los juegos de PC.

El driver es propio, escrito desde cero. Los juegos pueden ver el volante de dos formas, y se cambia con un botón:

- **Volante genérico:** para juegos que admiten volantes, como Bus Simulator.
- **Mando de Xbox:** para juegos que solo aceptan mandos conocidos.

> **Versión de pruebas.** Solo se ha probado en un PC y con un volante. El driver todavía no tiene firma pública, así que para instalarlo hay que compilarlo en tu PC. El `.exe` es el programa de control: **no instala el driver**.

## Qué hace el programa

- Dibuja el volante en directo, con los grados, los pedales y los botones.
- Muestra lo que está recibiendo el juego.
- Activa y desactiva el driver con un botón.
- Ajusta el giro, la zona muerta, la suavidad, los pedales y los botones.
- Aprende los controles con un asistente que te va diciendo en voz alta qué mover.

## Qué necesitas

- Windows 11 de 64 bits.
- El volante conectado por USB.
- Permisos de administrador para instalar el driver.

## Empezar

1. Instala el driver y el lector: [docs/instalar.md](docs/instalar.md).
2. Abre el programa de una de estas dos formas:
   - **Sin Python:** abre `exe\VolantePC.exe`.
   - **Con Python 3.12 o posterior:**

     ```powershell
     pip install -r requirements.txt
     python programa.py
     ```

3. Pulsa **Aprender controles** y sigue los pasos.
4. Deja el programa abierto mientras juegas.

El programa recuerda la última configuración, también si cambias entre Python y el `.exe`.

## Documentación

- [Instalar y desinstalar](docs/instalar.md)
- [Usar el programa y configurar juegos](docs/usar.md)
- [Problemas frecuentes](docs/problemas.md)
- [Cómo funciona por dentro](docs/como-funciona.md)

## Juegos probados

| Juego | Modo | Resultado |
|---|---|---|
| Bus Simulator 27 | Volante genérico | Detecta el giro, el acelerador y el freno por separado |
| Forza Horizon 5 | Mando de Xbox | Pendiente de confirmar |

## Aviso

Proyecto independiente, sin relación con Thrustmaster, Ferrari, Microsoft ni Xbox. Sus nombres solo se usan para indicar la compatibilidad.
