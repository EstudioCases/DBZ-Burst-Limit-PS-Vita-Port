# Dragon Ball Z: Burst Limit para PS Vita

**Arena 228 · Generador 2.28.0 · EstudioCases** &nbsp; | &nbsp; [English](#english) &nbsp; | &nbsp; [Guía de compilación](BUILDING.md)

[**Descargar para Windows x64 · 69,33 MiB**](https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port/releases/download/v2.28.0/BurstLimitVita-2.28.0-win64.exe) · [SHA-256](https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port/releases/download/v2.28.0/SHA256SUMS.txt) · [Notas de la versión](https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port/releases/tag/v2.28.0)

[**Ficha y trofeos de EstudioCases Network**](https://estudiocases-trofeos.laboleradelgaming.workers.dev/#/trofeos/burst-limit-vita)

Genera **Arena228.vpk** y los datos para tu PS Vita a partir de tu copia europea PAL de Xbox 360. El juego funciona de forma nativa en Vita. El conversor incluye el motor ARM ya compilado y procesa los archivos en tu PC. Puedes usarlo sin instalar el SDK de Vita, Python, un compilador ni un emulador.

![Generador de Arena 228 para Windows, con selección de origen y destino](docs/builder-es.png)

## Si ya juegas a Arena 223–227

**Solo necesitas pasar el nuevo VPK a la Vita** si ya tienes los 193 archivos compatibles en `ux0:data/BL216/`. Haz una copia de seguridad de `ux0:data/BLVIT0219.*` y reserva 800 MiB libres. Genera el paquete en el PC con tu copia PAL, copia `Arena228.vpk` a `ux0:VPK/` e instálalo en VitaShell. Abre **Burst Limit - Arena 228**. Puedes mantener la versión anterior. Ambas usan las mismas partidas, ajustes y trofeos locales.

## Jugar por Internet con EC Play 2.1

1. Activa el Wi-Fi de la Vita y entra en **Versus → Batalla online**. Para jugar en la misma habitación sin cuenta sigue disponible **Ad Hoc**. Ambos jugadores necesitan Arena 228.
2. Pulsa **Iniciar sesión** o **Crear cuenta**. Toca **Contraseña** o selecciónala con **X**. El teclado integrado admite la pantalla táctil y los botones. Pulsa **Triángulo** para aceptar el campo. Guarda la clave de recuperación en privado cuando aparezca. **Usar un código** permite entrar con el código de 12 caracteres de *Vincular mod* en la ficha.
3. Elige **Partida rápida** o **Crear sala privada**. En una sala privada, comparte solo el código de sala de **10 caracteres** con tu rival. El otro jugador elige **Entrar con código**.
4. Al conectar, cada jugador pulsa **Estoy listo**. Elegid luchadores y escenario. Al terminar el combate podéis volver a la sala para repetir o cambiar de personaje.

| Acceso desde Vita | Sala para dos |
| --- | --- |
| ![Acceso a EC Play 2.1](docs/online228.png) | ![Sala privada con dos perfiles de prueba](docs/sala228.png) |

**Trofeos.** Puedes seguir jugando sin cuenta. Si activas **Sincronizar trofeos**, se envía el progreso local a la colección de EstudioCases. Las partidas de Ad Hoc e Internet cuentan para los dos objetivos multijugador. Hay un contador de diez partidas para el anfitrión y otro de diez para el invitado. El servicio concede el platino al completar los 50 objetivos. [Ver la colección y los controles](docs/trofeos.md).

**Comunicación.** Con Cuadrado abres la Guía EC. En la sala, **Comunicación** permite escribir, silenciar y denunciar. El micrófono empieza apagado. Para cortarlo durante el combate, pulsa SELECT o mantén dos dedos en la parte superior de la pantalla durante 0,35 segundos. El buzón requiere permiso de los dos jugadores. Mantén en privado los archivos de sesión `BLVIT0219.ec0` y `BLVIT0219.ec1` si activas **Recordar en esta Vita**.

**Conexión.** El juego avisa antes de compartir la dirección IP con el rival. Los datos de combate viajan por una conexión directa UDP. Algunas redes móviles, cortafuegos y routers impiden esa conexión. En ese caso prueba otra red o usa Ad Hoc. El sistema de cuentas y salas se cierra al salir de Batalla online. En combate, el retardo de entrada se ajusta al iniciar la partida. Una conexión irregular todavía puede producir pausas.

[Códigos, privacidad, solución de problemas y pruebas](docs/arena228.md#español)

## Controles y combate

- Se han ajustado el daño por combo, las ventanas de impacto, las guardias y el gasto y la recuperación de ki al contrastarlos con la edición PAL.
- **Recompensas** se abre desde el menú principal. Pulsa Triángulo para ver los trofeos y L o R para filtrar la lista.
- En local, toca el reloj o el símbolo de pausa para pausar y reanudar. Cuadrado abre Versus desde el título y el menú principal. [Ver controles y cambios de combate](docs/arena227.md).
- **Sincronización labial en inglés perfecta** viene activada por defecto. Puedes desactivarla y guardar el cambio en Opciones. Solo afecta a la boca con las voces inglesas. Se conservan las voces japonesas, la duración de las escenas y los planos.

## Antes de empezar

| Necesitas | Detalles |
| --- | --- |
| Juego | Tu edición PAL europea de Xbox 360. Usa una carpeta con `default.xex` y `LONG2DATA` o una ISO XDVDFS legible. |
| PC | Windows 10 u 11 de 64 bits, .NET Framework 4.8 y las fuentes de Windows Impact y Arial Bold. Se recomienda un SSD. |
| Espacio en el PC | 36 GiB libres en NTFS o 48 GiB en exFAT. Elige un destino corto y separado del juego, como `D:\Vita`. |
| Consola | PS Vita compatible con aplicaciones caseras, VitaShell y 14 GiB libres en `ux0:`. |
| Vídeo | El programa descarga [FFmpeg 9.1 Essentials de GyanD](https://github.com/GyanD/codexffmpeg/releases/tag/9.1) desde GitHub, unos 119 MB. Para usarlo sin conexión, deja [el ZIP exacto](https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip) sin extraer junto al EXE. |

## De la copia PAL a la consola

1. Abre `BurstLimitVita-2.28.0-win64.exe` en el PC.
2. En **Copia del juego**, elige la carpeta, `default.xex` o la ISO. También puedes arrastrarlos a la ventana. Selecciona una carpeta de destino del PC.
3. Pulsa **Crear VPK y datos**. El conversor identifica la edición, prepara las escenas, los modelos y el sonido, y comprueba el paquete. Espera al mensaje de finalización. Puede tardar bastante, sobre todo con un disco mecánico.
4. Abre la carpeta generada. **Verificar conversión** permite volver a comprobar el VPK y los 193 archivos externos seleccionando `SHA256SUMS.txt` dentro de esa carpeta.
5. Haz una copia de tus partidas y, si usas una edición anterior de Arena, guarda también su carpeta de datos. En VitaShell, selecciona el dispositivo USB correspondiente a `ux0:` y pulsa SELECT.
6. Copia **el contenido de la carpeta `ux0`** a la raíz de la unidad. Las carpetas `VPK` y `data` deben quedar en la raíz. Evita crear una carpeta `ux0` adicional.
7. Espera a que termine la copia, expulsa la unidad en Windows y cierra el USB en VitaShell. Instala `ux0:VPK/Arena228.vpk` y abre *Burst Limit* desde LiveArea. Conserva los archivos externos en su sitio.

```text
BurstLimitVita/
├── LEEME.txt
├── SHA256SUMS.txt
└── ux0/
    ├── VPK/Arena228.vpk
    └── data/BL216/
        ├── data/      (190 archivos)
        └── pieces/    (3 archivos)
```

El resultado ocupa aproximadamente **12,96 GB**. Nueve bancos adicionales van dentro del VPK. El identificador de la aplicación es `BLVIT0228`. Los datos guardados de Arena usan `ux0:data/BLVIT0219.sav`, `.tro0` y `.tro1`. El conversor deja las partidas fuera del paquete y crea una carpeta numerada si el destino ya existe.

## Qué incluye esta versión

- Crónicas Z con 54 encuentros, entrenamiento, tutorial, combates y desafíos.
- Textos en español, inglés, alemán, francés e italiano. Voces en inglés y japonés, con sonido estéreo.
- Control con los botones de Vita, selección táctil en los menús y gestos de deslizamiento en el combate aéreo.
- **Multijugador para dos** por Ad Hoc local o por Internet con EC Play 2.1. Las dos consolas deben usar Arena 228.
- [50 trofeos y un platino](docs/trofeos.md) en la colección local. También puedes acceder pulsando Triángulo dos veces desde el mapa de Crónicas Z. Dos trofeos requieren otra consola. El progreso no se sincroniza con PSN ni aparece en la aplicación Trofeos de Sony.

| Combate | Escena de historia |
| --- | --- |
| ![Combate y aviso de una pieza dramática](docs/combate.png) | ![Escena de Piccolo con subtítulos en español](docs/historia.png) |

*Capturas de desarrollo del port en PC. La imagen y la fluidez pueden variar en consola.*

## Compatibilidad y límites

- La comprobación de entrada se ciñe a [diez archivos de la edición comprobada](converter/index/pal.json). Si un archivo falta o cambia, el programa indica cuál. No mezcles revisiones, regiones ni archivos modificados.
- Solo se lee la estructura de archivos accesible. El conversor calcula la huella de `default.xex` para reconocer la edición. Nunca lo ejecuta ni lo incorpora a la salida. No incluye claves ni herramientas para retirar protecciones.
- Los menús apuntan a 60 FPS y los combates a 30 FPS con lógica a 60 Hz. Puede haber caídas en remates y escenas con muchos efectos. Se ha probado la sala y un combate completo en dos instancias de Vita3K con el servicio de pruebas local. Queda validar Ad Hoc e Internet con dos consolas físicas.
- Algunas secuencias largas y los avances al salir de un ataque aún pueden diferir de la edición PAL. [Alcance de las comparaciones](docs/arena227.md#comparacion).
- Si algo falla, revisa el registro local y [abre una incidencia](https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port/issues). Indica la versión, el paso y el mensaje de error. Oculta las rutas personales y evita adjuntar archivos del juego, vídeos, partidas o volcados de memoria.

## Distribución

Proyecto independiente de EstudioCases. La descarga contiene el motor nativo precompilado, elementos de interfaz, tablas de conversión y herramientas de Windows. La imagen de disco, el ejecutable de Xbox 360, los vídeos, la música, los bancos convertidos y los SDK quedan fuera de la descarga. El código de este repositorio corresponde al generador. El motor ARM se distribuye compilado.

Usa una copia legítima que tengas derecho a convertir y conserva los archivos generados para uso personal. Las marcas y los materiales del juego pertenecen a sus respectivos titulares. Esta versión es independiente de los titulares de la franquicia y de las plataformas. Consulta [componentes y licencias](TERCEROS.md).

---

## English

[**Download for Windows x64 · 69.33 MiB**](https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port/releases/download/v2.28.0/BurstLimitVita-2.28.0-win64.exe) · [SHA-256](https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port/releases/download/v2.28.0/SHA256SUMS.txt) · [Release notes](https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port/releases/tag/v2.28.0)

[**EstudioCases Network game page and trophies**](https://estudiocases-trofeos.laboleradelgaming.workers.dev/#/trofeos/burst-limit-vita)

Arena 228 builds a native PS Vita game package from your own **European PAL Xbox 360** copy. The Windows application includes the compiled ARM engine and processes your game files locally. No Vita SDK, compiler, emulator or separate Python installation is required.

**Upgrading from Arena 223–227?** If the 193 compatible files are already in `ux0:data/BL216/`, keep them in place. Back up `ux0:data/BLVIT0219.*` and allow 800 MiB of free space on the Vita. Run the new builder on your PC, copy only `Arena228.vpk` to `ux0:VPK/` and install it in VitaShell. Launch **Burst Limit - Arena 228**. You can keep the earlier version installed. Both use the same saves, settings and local trophies.

**New since Arena 224** · Combat changes cover combo scaling, hit timing, guarding and ki use. Open **Rewards** from the main menu, then press Triangle for trophies. Tap the timer or pause symbol in local play to pause or resume. Optional English lip sync is enabled by default and can be saved in Options. It leaves Japanese speech and shot timing intact. [Controls and known differences](docs/arena227.md#english).

## Playing online with EC Play 2.1

1. Connect the Vita to Wi-Fi and open **Versus → Online battle**. Both players need Arena 228. Local Ad Hoc works without an account.
2. Sign in with your EstudioCases ID or create an account on the Vita. Tap **Password** or select it with **X** to open the in-game keyboard. Use touch or buttons, then press **Triangle** to accept the field. Keep the recovery key private. Alternatively, select **Use a code** for the 12-character account link code from *Vincular mod* on the game page.
3. Select **Quick match** or **Create private room**. Share only the **10-character room code** with your opponent. They should select **Join with a code**.
4. Both players select **Ready** to pick fighters and a stage. Return to the room for a rematch.

Trophy sync is optional. Host and guest goals each count ten confirmed matches across Ad Hoc and Internet play. The service grants the platinum once all 50 goals are complete. Square opens the EC Guide. Voice capture is off by default. To stop it during gameplay, press SELECT or hold two fingers in the top fifth of the screen for 0.35 seconds. Only allow inbox access with people you trust. Keep the encrypted local profile files private.

Matches use a direct UDP connection. Your opponent can see your IP address. Restricted routers or mobile networks can prevent a match, and poor connectivity may cause stalls. Quit Online to shut down networking.

[Codes, privacy, troubleshooting and testing](docs/arena228.md#english)

## Installation

<details>
<summary>Windows application in English</summary>

![Windows application in English](docs/builder-en.png)

</details>

1. Use 64-bit Windows 10 or 11 with .NET Framework 4.8 and the standard Impact and Arial Bold fonts. Allow 36 GiB free on NTFS or 48 GiB on exFAT. A short path on an SSD is recommended.
2. Open `BurstLimitVita-2.28.0-win64.exe`. Select a folder containing `default.xex` and `LONG2DATA`, point to `default.xex`, or select a readable XDVDFS ISO. Choose a separate PC output folder and press **Build VPK and data**.
3. The tool checks ten files against the supported disc revision. It downloads [GyanD's FFmpeg 9.1 Essentials ZIP](https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip) from GitHub if needed. For offline use, put that exact ZIP next to the executable. Leave it zipped.
4. Wait for completion. **Verify conversion** can recheck the package by reading the generated `SHA256SUMS.txt`. The output is about 12.96 GB. The VPK contains nine internal banks. Keep the 193 external files in the generated folder structure.
5. Back up your saves and any earlier Arena data. Allow 14 GiB of free space on the homebrew-enabled Vita. Start USB mode in VitaShell for the storage device mounted as `ux0:`. Copy the **contents** of the generated `ux0` folder to its root.
6. Eject the drive, exit USB mode and install `ux0:VPK/Arena228.vpk` in VitaShell. Launch the game from LiveArea. Keep `ux0:data/BL216/data/` and `ux0:data/BL216/pieces/` in place.

Includes Z Chronicles, training, tutorials, challenges and battles. Text is available in English, Spanish, German, French and Italian, with English and Japanese voices. Both local Ad Hoc and online battles require Arena 228 on both systems. Press Triangle twice from the Z Chronicles map for the local collection of 50 trophies and a platinum. Two require another Vita. There is no PSN integration.

Targets are 60 FPS in menus and 30 FPS in combat with 60 Hz logic. Effects-heavy sequences can slow down. Some long input sequences and dashes during recovery still differ from the PAL game. An end-to-end online match used two Vita3K instances and a local test service. Physical console testing is still pending. The screenshots are from PC development builds.

This independent project distributes the Windows builder source and the compiled native engine. It does not include a disc image, the original Xbox executable, movies, music, converted banks or development kits. Use a legitimate copy you are entitled to convert. Keep the result for personal use. All original marks and materials belong to their respective owners. [Third-party notices](TERCEROS.md) · [Build guide](BUILDING.md)
