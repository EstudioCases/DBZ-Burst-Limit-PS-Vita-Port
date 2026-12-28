# Componentes y procedencia

El generador de Windows integra el motor ARM precompilado de *Arena 228*, elementos de interfaz y los conversores del proyecto de EstudioCases. Las tablas de `converter/index`, `converter/tests` y `converter/vita` describen la revisión compatible, los índices de recursos y las dimensiones que espera el motor. Las imágenes de la cabecera y el icono del generador proceden de dos capturas PNG del port, la pantalla de título y una escena de historia. Ambas se incluyen en el EXE y en la carpeta `docs`. La ilustración del menú Recompensas forma parte de la interfaz de la adaptación y se encuentra en `converter/art/rewards.rgba`.

Hace falta una copia PAL para producir los archivos de Vita. El ejecutable de Xbox 360 se lee únicamente para identificar la revisión. Los archivos del juego se procesan en el PC del usuario. El único recurso de red del generador es la descarga de la herramienta de vídeo descrita a continuación, que se puede evitar aportando el ZIP indicado. No hay telemetría ni subida de la copia.

EstudioCases conserva sus derechos sobre las aportaciones originales. No se asigna una licencia de software libre a las aportaciones propias en esta versión. Los componentes externos mantienen sus respectivas licencias. Los derechos de las marcas y de los materiales del juego corresponden a sus titulares. Proyecto independiente, sin afiliación oficial con los titulares de las plataformas ni de la franquicia.

## Entorno portátil de Windows

La lista de descargas con las versiones y huellas SHA-256 está en [windows/sources.json](windows/sources.json). Los avisos que acompañan a los paquetes se conservan en el ejecutable y en [licenses](licenses).

| Componente | Avisos incluidos |
| --- | --- |
| [CPython 3.12.10 para Windows x64](https://www.python.org/downloads/release/python-31210/) | [Licencia de Python](licenses/CPython/LICENSE.txt). Se usa el [paquete integrado](https://docs.python.org/3.12/using/windows.html#the-embeddable-package) con rutas locales y aislamiento del intérprete del sistema. |
| [NumPy 2.0.2](https://pypi.org/project/numpy/2.0.2/) | [NumPy y bibliotecas incluidas](licenses/numpy-2.0.2.dist-info/LICENSE.txt) |
| [Numba 0.60.0](https://pypi.org/project/numba/0.60.0/) | [Licencia](licenses/numba-0.60.0.dist-info/LICENSE) y [componentes](licenses/numba-0.60.0.dist-info/LICENSES.third-party) |
| [llvmlite 0.43.0](https://pypi.org/project/llvmlite/0.43.0/) | [Licencia](licenses/llvmlite-0.43.0.dist-info/LICENSE) y [componentes](licenses/llvmlite-0.43.0.dist-info/LICENSE.thirdparty) |
| [Pillow 11.1.0](https://pypi.org/project/pillow/11.1.0/) | [Licencias](licenses/pillow-11.1.0.dist-info/LICENSE) |

El programa de escritorio usa .NET Framework y las fuentes de Windows instaladas en el sistema. Los ayudantes de conversión se compilan para Windows x64. No se distribuyen SDK, compiladores, credenciales ni claves de los fabricantes de las consolas.

## FFmpeg

El vídeo se procesa invocando `ffmpeg.exe` y `ffprobe.exe` como programas externos. El lanzador puede obtener [la distribución 9.1 Essentials de GyanD](https://github.com/GyanD/codexffmpeg/releases/tag/9.1) directamente en GitHub. Este archivo ZIP se descarga por separado y no va integrado en el EXE. La aplicación comprueba la huella del archivo y las de ambos programas antes de usarlos.

- [ZIP exacto para trabajar sin conexión](https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip)
- `SHA-256 b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd`
- [Proyecto FFmpeg y código fuente](https://ffmpeg.org/download.html) · [Avisos de licencia](https://ffmpeg.org/legal.html) · [Distribuidor para Windows](https://www.gyan.dev/ffmpeg/builds/)

## English

EstudioCases retains its rights to its own contributions. This release does not apply an open-source license to those contributions. Each third-party component remains subject to its own terms. See the table above and [licenses](licenses) for notices. The Windows builder includes the precompiled ARM engine, the rewards menu artwork, interface resources and conversion metadata. It processes your PAL files locally and downloads the external FFmpeg package only if needed. No Xbox 360 game executable, disc image, preconverted game banks or console SDK is distributed. This is an independent project. Game materials and trademarks belong to their respective owners.

## Red de Arena 228

EC Play 2.1 y su guía son de EstudioCases. Consulta [las licencias y avisos](converter/licenses/EC228.txt) de Mbed TLS 3.6.8, jsmn y los datos de Unicode 15.0. El conversor conserva estos avisos en el VPK.
