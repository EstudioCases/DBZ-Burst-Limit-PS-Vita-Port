# Cómo compilar el generador de Windows

Para jugar basta con [el generador para Windows x64](https://github.com/EstudioCases/DBZ-Burst-Limit-PS-Vita-Port/releases/download/v2.28.0/BurstLimitVita-2.28.0-win64.exe) y tu copia PAL. Este documento describe cómo reconstruir el conversor de Windows.

## Qué se compila

Este repositorio contiene el lanzador de Windows, la lectura de la copia PAL, la conversión de datos, los ayudantes x64 y el empaquetado para Vita. El motor ARM de Arena 228 es un módulo precompilado de esta versión. Se puede recuperar del EXE publicado sin instalarlo. El procedimiento no recompila ese módulo y no usa ningún SDK de consola.

## Entorno

- Windows x64, Python 3.11 o posterior para preparar la distribución y .NET Framework 4.8.
- Visual Studio 2022 o Build Tools con las herramientas C++ para escritorio x64 y el SDK de Windows.
- Los paquetes fijados en [windows/sources.json](windows/sources.json). Al construir el EXE se descargan a una caché local y se comprueba cada huella.

Abre una consola **x64 Native Tools Command Prompt for VS 2022** en la raíz del proyecto. Deja el EXE de la versión en la raíz o ajusta la ruta al archivo.

```bat
start "" /wait BurstLimitVita-2.28.0-win64.exe --extract-core arena228.arm
certutil -hashfile arena228.arm SHA256
python -B build.py --work dist\arena228 --core arena228.arm
```

La huella SHA-256 esperada del módulo es `852cce50e026d9b030e9aacc34ae3ad292583db860218dce98be632bc288c3cc`. Elige una carpeta de trabajo nueva. La salida estará en `dist\arena228\BurstLimitVita-2.28.0-win64.exe`. Las marcas de tiempo de los compiladores y la versión local del compilador pueden cambiar el SHA-256 del lanzador.

## Flujo y comprobaciones

1. [Operation.cs](windows/Operation.cs) verifica y extrae el entorno en un directorio de trabajo aislado. Sin parámetros, [MainWindow.cs](windows/MainWindow.cs) abre la interfaz en español o inglés.
2. [pal_input.py](converter/pal_input.py) valida tamaños y huellas. Solo copia nueve archivos de datos al directorio de trabajo. El lector de ISO se limita a volúmenes legibles con [estructura XDVDFS](https://xboxdevwiki.net/XDVDFS). Ignora los nombres ajenos al [manifiesto](converter/index/pal.json).
3. [video_runtime.py](converter/video_runtime.py) valida el ZIP de vídeo y sus dos binarios. Para trabajar sin red coloca `ffmpeg-9.1-essentials_build.zip` al lado del EXE. Consulta [TERCEROS.md](TERCEROS.md).
4. [steps.py](converter/steps.py) y [scheduler.py](converter/scheduler.py) ordenan las 160 tareas por dependencias y ajustan la concurrencia a la memoria disponible.
5. [check_banks.py](converter/tools/check_banks.py) comprueba las estructuras que espera el motor. [package_vita.py](converter/package_vita.py) escribe el VPK y la carpeta de la tarjeta y crea un manifiesto de integridad. La carpeta final solo aparece al completar la conversión.

El VPK de la 228 conserva los nueve bancos de la 227. [poses227.py](converter/tools/poses227.py), [links227.py](converter/tools/links227.py), [rush227.py](converter/tools/rush227.py) y [roles227.py](converter/tools/roles227.py) los generan a partir de la copia local. El programa comprueba sus huellas, la del motor y la de la ilustración del menú. El [índice](converter/index/banks.json) enumera los 202 bancos y archivos de datos, de los que 193 se instalan fuera del VPK.

Puedes ejecutar las pruebas sintéticas desde la raíz del repositorio sin archivos PAL ni conexión de red.

```bat
python -B -m unittest discover -s checks -v
```

Ejemplos de consola para una copia propia. Esta aplicación gráfica usa `start /wait` en cmd para que el proceso que la invoca espere hasta el final.

```bat
start "" /wait BurstLimitVita-2.28.0-win64.exe --check "D:\Mi copia PAL"
start "" /wait BurstLimitVita-2.28.0-win64.exe --build "D:\Mi copia PAL" "D:\Vita"
start "" /wait BurstLimitVita-2.28.0-win64.exe --build "D:\Juego PAL.iso" "D:\Vita" --offline
start "" /wait BurstLimitVita-2.28.0-win64.exe --verify "D:\Vita\BurstLimitVita"
```

El registro se guarda en el directorio de destino durante una conversión. Para comprobaciones independientes se usa la carpeta temporal del sistema. La opción `--keep-work` mantiene también el directorio de trabajo, que puede ocupar decenas de GiB y contener datos de tu copia. No lo compartas.

| Salida | Significado |
| --- | --- |
| 0 | Operación completada |
| 2 | Parámetros incorrectos |
| 3 | Copia incompatible, ruta o espacio |
| 4 | Descarga o comprobación de FFmpeg |
| 5 | Error de lectura o escritura |
| 6 | Conversión o verificación fallida |
| 7 u 8 | Fallo del lanzador |
| 130 | Cancelación |

## Building in English

The released EXE runs without a console SDK. To rebuild the Windows program, open the x64 Visual Studio developer prompt, extract the compiled ARM module from the release using `--extract-core`, check its hash above and run `python -B build.py --work dist\arena228 --core arena228.arm`. Python 3.11+, .NET Framework 4.8 and the MSVC x64 desktop toolchain are needed for this developer build. The supplied ARM module is not rebuilt. Use a fresh output directory and keep game data outside the repository.
