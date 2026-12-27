# Dragon Ball Z: Burst Limit para PS Vita

**Arena 227 · Generador 2.27.0 · EstudioCases** &nbsp; | &nbsp; [English](#english) &nbsp; | &nbsp; [Guía de compilación](BUILDING.md)

[**Descargar el generador para Windows x64**](https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port/releases/download/v2.27.0/BurstLimitVita-2.27.0-win64.exe) &nbsp; · &nbsp; [SHA-256](https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port/releases/download/v2.27.0/SHA256SUMS.txt) &nbsp; · &nbsp; [Notas de la versión](https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port/releases/tag/v2.27.0)

Genera **Arena227.vpk** y los datos para tu PS Vita a partir de tu copia europea PAL de Xbox 360. El juego funciona de forma nativa en Vita. El conversor incluye el motor ARM ya compilado y procesa los archivos en tu PC. Puedes usarlo sin instalar el SDK de Vita, Python, un compilador ni un emulador.

![Generador de Arena 227 para Windows, con selección de origen y destino](docs/builder-es.png)

## Si ya juegas a Arena 223–226

**Solo necesitas pasar el nuevo VPK a la Vita** si ya tienes los 193 archivos compatibles en `ux0:data/BL216/`. Haz una copia de seguridad de `ux0:data/BLVIT0219.*` y reserva 800 MiB libres. Genera el paquete en el PC con tu copia PAL, copia `Arena227.vpk` a `ux0:VPK/` e instálalo en VitaShell. Abre **Burst Limit - Arena 227**. Puedes mantener la versión anterior. Ambas usan las mismas partidas, ajustes y trofeos locales.

## Novedades desde la 224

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

1. Descarga el **EXE** desde [Releases](https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port/releases/tag/v2.27.0). La descarga «Source code» contiene el código del conversor.
2. En **Copia del juego**, elige la carpeta, `default.xex` o la ISO. También puedes arrastrarlos a la ventana. Selecciona una carpeta de destino del PC.
3. Pulsa **Crear VPK y datos**. El conversor identifica la edición, prepara las escenas, los modelos y el sonido, y comprueba el paquete. Espera al mensaje de finalización. Puede tardar bastante, sobre todo con un disco mecánico.
4. Abre la carpeta generada. **Verificar conversión** permite volver a comprobar el VPK y los 193 archivos externos seleccionando `SHA256SUMS.txt` dentro de esa carpeta.
5. Haz una copia de tus partidas y, si usas una edición anterior de Arena, guarda también su carpeta de datos. En VitaShell, selecciona el dispositivo USB correspondiente a `ux0:` y pulsa SELECT.
6. Copia **el contenido de la carpeta `ux0`** a la raíz de la unidad. Las carpetas `VPK` y `data` deben quedar en la raíz. Evita crear una carpeta `ux0` adicional.
7. Espera a que termine la copia, expulsa la unidad en Windows y cierra el USB en VitaShell. Instala `ux0:VPK/Arena227.vpk` y abre *Burst Limit* desde LiveArea. Conserva los archivos externos en su sitio.

```text
BurstLimitVita/
├── LEEME.txt
├── SHA256SUMS.txt
└── ux0/
    ├── VPK/Arena227.vpk
    └── data/BL216/
        ├── data/      (190 archivos)
        └── pieces/    (3 archivos)
```

El resultado ocupa aproximadamente **12,96 GB**. Nueve bancos adicionales van dentro del VPK. El identificador de la aplicación es `BLVIT0227`. Los datos guardados de Arena usan `ux0:data/BLVIT0219.sav`, `.tro0` y `.tro1`. El conversor deja las partidas fuera del paquete y crea una carpeta numerada si el destino ya existe.

## Qué incluye esta versión

- Crónicas Z con 54 encuentros, entrenamiento, tutorial, combates y desafíos.
- Textos en español, inglés, alemán, francés e italiano. Voces en inglés y japonés, con sonido estéreo.
- Control con los botones de Vita, selección táctil en los menús y gestos de deslizamiento en el combate aéreo.
- Multijugador **Ad Hoc local** entre dos consolas con Arena 227. Las partidas por Internet quedan fuera de esta edición.
- [50 trofeos y un platino](docs/trofeos.md) en la colección local. También puedes acceder pulsando Triángulo dos veces desde el mapa de Crónicas Z. Dos trofeos requieren otra consola. El progreso no se sincroniza con PSN ni aparece en la aplicación Trofeos de Sony.

| Combate | Escena de historia |
| --- | --- |
| ![Combate y aviso de una pieza dramática](docs/combate.png) | ![Escena de Piccolo con subtítulos en español](docs/historia.png) |

*Capturas de desarrollo del port en PC. La imagen y la fluidez pueden variar en consola.*

## Compatibilidad y límites

- La comprobación de entrada se ciñe a [diez archivos de la edición comprobada](converter/index/pal.json). Si un archivo falta o cambia, el programa indica cuál. No mezcles revisiones, regiones ni archivos modificados.
- Solo se lee la estructura de archivos accesible. El conversor calcula la huella de `default.xex` para reconocer la edición. Nunca lo ejecuta ni lo incorpora a la salida. No incluye claves ni herramientas para retirar protecciones.
- Los menús apuntan a 60 FPS y los combates a 30 FPS con lógica a 60 Hz. Puede haber caídas en remates y escenas con muchos efectos. La edición final sigue pendiente de una partida completa en hardware y de una validación de Ad Hoc con dos Vitas.
- Algunas secuencias largas y los avances al salir de un ataque aún pueden diferir de la edición PAL. [Alcance de las comparaciones](docs/arena227.md#comparacion).
- Si algo falla, revisa el registro local y [abre una incidencia](https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port/issues). Indica la versión, el paso y el mensaje de error. Oculta las rutas personales y evita adjuntar archivos del juego, vídeos, partidas o volcados de memoria.

## Distribución

Proyecto independiente de EstudioCases. La descarga contiene el motor nativo precompilado, elementos de interfaz, tablas de conversión y herramientas de Windows. La imagen de disco, el ejecutable de Xbox 360, los vídeos, la música, los bancos convertidos y los SDK quedan fuera de la descarga. El código publicado corresponde al generador. El motor ARM se distribuye compilado.

Usa una copia legítima que tengas derecho a convertir y conserva los archivos generados para uso personal. Las marcas y los materiales del juego pertenecen a sus respectivos titulares. Esta versión es independiente de los titulares de la franquicia y de las plataformas. Consulta [componentes y licencias](TERCEROS.md).

---

## English

[**Download the Windows x64 builder**](https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port/releases/download/v2.27.0/BurstLimitVita-2.27.0-win64.exe) · [SHA-256](https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port/releases/download/v2.27.0/SHA256SUMS.txt)

Arena 227 builds a native PS Vita game package from your own **European PAL Xbox 360** copy. The Windows application includes the compiled ARM engine and processes your game files locally. No Vita SDK, compiler, emulator or separate Python installation is required.

**Upgrading from Arena 223–226?** If the 193 compatible files are already in `ux0:data/BL216/`, keep them in place. Back up `ux0:data/BLVIT0219.*` and allow 800 MiB of free space on the Vita. Run the new builder on your PC, copy only `Arena227.vpk` to `ux0:VPK/` and install it in VitaShell. Launch **Burst Limit - Arena 227**. You can keep the earlier version installed. Both use the same saves, settings and local trophies.

**New since Arena 224** · Combat changes cover combo scaling, hit timing, guarding and ki use. Open **Rewards** from the main menu, then press Triangle for trophies. Tap the timer or pause symbol in local play to pause or resume. Optional English lip sync is enabled by default and can be saved in Options. It leaves Japanese speech and shot timing intact. [Controls and known differences](docs/arena227.md#english).

<details>
<summary>Windows application in English</summary>

![Windows application in English](docs/builder-en.png)

</details>

1. Use 64-bit Windows 10 or 11 with .NET Framework 4.8 and the standard Impact and Arial Bold fonts. Allow 36 GiB free on NTFS or 48 GiB on exFAT. A short path on an SSD is recommended.
2. Open the EXE from [Releases](https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port/releases/tag/v2.27.0). Select a folder containing `default.xex` and `LONG2DATA`, point to `default.xex`, or select a readable XDVDFS ISO. Choose a separate PC output folder and press **Build VPK and data**.
3. The tool checks ten files against the supported disc revision. It downloads [GyanD's FFmpeg 9.1 Essentials ZIP](https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip) from GitHub if needed. For offline use, put that exact ZIP next to the executable. Leave it zipped.
4. Wait for completion. **Verify conversion** can recheck the package by reading the generated `SHA256SUMS.txt`. The output is about 12.96 GB. The VPK contains nine internal banks. Keep the 193 external files in the generated folder structure.
5. Back up your saves and any earlier Arena data. Allow 14 GiB of free space on the homebrew-enabled Vita. Start USB mode in VitaShell for the storage device mounted as `ux0:`. Copy the **contents** of the generated `ux0` folder to its root.
6. Eject the drive, exit USB mode and install `ux0:VPK/Arena227.vpk` in VitaShell. Launch the game from LiveArea. Keep `ux0:data/BL216/data/` and `ux0:data/BL216/pieces/` in place.

Includes Z Chronicles, training, tutorials, challenges and battles. Text is available in English, Spanish, German, French and Italian, with English and Japanese voices. Multiplayer is local Ad Hoc only. Use Arena 227 on both systems. Press Triangle twice from the Z Chronicles map for the local collection of 50 trophies and a platinum. Two require another Vita. There is no PSN integration.

Targets are 60 FPS in menus and 30 FPS in combat with 60 Hz logic. Effects-heavy sequences can slow down. Some long input sequences and dashes during recovery still differ from the PAL game. The final package still needs a complete hardware playthrough and two-Vita Ad Hoc validation. The screenshots are from PC development builds.

This independent project distributes the Windows builder source and the compiled native engine. It does not include a disc image, the original Xbox executable, movies, music, converted banks or development kits. Use a legitimate copy you are entitled to convert. Keep the result for personal use. All original marks and materials belong to their respective owners. [Third-party notices](TERCEROS.md) · [Build guide](BUILDING.md)
