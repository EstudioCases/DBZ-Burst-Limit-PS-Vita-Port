"""Build the x64 launcher from a clean checkout in a VS x64 developer prompt."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent
WIN = ROOT / "windows"
SOURCES = json.loads((WIN / "sources.json").read_bytes())
PROGRAM = "BurstLimitVita-2.28.0-win64.exe"
CORE_SHA = "eed96871255d4dfd4439893760f728eb501b3cd7b1bb673039ea6f98b5fd2408"
HELPERS = ("tools/palvoice.dll", "tools/palbgm.dll", "tools/sound.dll", "tools/stage_encoder.dll",
           "tools/trial_pack.dll", "movie/aix_pcm.exe")


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def upstream(cache, package):
    item = SOURCES[package]
    path = cache / item["name"]
    if not path.exists():
        print("Downloading", path.name, flush=True)
        request = urllib.request.Request(item["url"], headers={"User-Agent": "Arena228-Build/2.28.0"})
        with urllib.request.urlopen(request, timeout=100) as stream, path.open("xb") as f:
            shutil.copyfileobj(stream, f, 1024 * 1024)
    if sha(path) != item["sha256"]:
        raise ValueError(f"{path.name}: wrong SHA-256")
    return path


def runtime(dest, cache):
    for package in SOURCES:
        with zipfile.ZipFile(upstream(cache, package)) as archive:
            sub = dest if package == "CPython" else dest / "Lib/site-packages"
            for item in archive.infolist():
                if item.is_dir() or item.filename.endswith((".pdb", ".cat")):
                    continue
                target = (sub / item.filename).resolve()
                if not target.is_relative_to(sub.resolve()):
                    raise ValueError(item.filename)
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
    (dest / "python312._pth").write_text(
        "python312.zip\n.\nLib/site-packages\n../converter\n../converter/tools\n",
        encoding="ascii", newline="\n")


def prepare(work, core, cache):
    if sha(core) != CORE_SHA:
        raise ValueError("This release requires the Arena 228 ARM module.")
    kit = work / "kit"
    (kit / "core").mkdir(parents=True)
    shutil.copyfile(core, kit / "core/arena228.arm")
    code = ROOT / "converter"
    for src in code.rglob("*"):
        if not src.is_file() or src.suffix not in {".py", ".h", ".json", ".txt", ".tsv"}:
            continue
        if src.parent.name == "audio" or "__pycache__" in src.parts:
            continue
        dest = kit / "converter" / src.relative_to(code)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
    # The port's original rewards illustration is independent of the PAL disc.
    poster = code / "art/rewards.rgba"
    if sha(poster) != "13c2e507fc516b03b2dc5791ca9bace6f119d71c8f8ca22ca475dd1903be0348":
        raise ValueError("Invalid rewards illustration.")
    (kit / "converter/art").mkdir(exist_ok=True)
    shutil.copyfile(poster, kit / "converter/art/rewards.rgba")
    native = work / "native"
    for directory in ("audio", "tools", "movie"):
        dest = native / directory
        dest.mkdir(parents=True)
        for src in (code / directory).glob("*.[ch]"):
            shutil.copyfile(src, dest / src.name)
    shutil.copyfile(WIN / "helpers.cmd", native / "helpers.cmd")
    subprocess.run(["cmd.exe", "/d", "/c", "helpers.cmd"], check=True, cwd=native)
    for name in HELPERS:
        shutil.copyfile(native / name, kit / "converter" / name)
    runtime(kit / "runtime", cache)
    for name in ("TERCEROS.md", "windows/sources.json"):
        if (ROOT / name).is_file():
            shutil.copyfile(ROOT / name, kit / Path(name).name)
    return kit


def pack(kit, blob):
    with zipfile.ZipFile(blob, "x", allowZip64=False) as archive:
        for path in sorted(kit.rglob("*")):
            if not path.is_file():
                continue
            name = path.relative_to(kit).as_posix()
            if path.suffix.lower() in {".xex", ".iso", ".bin", ".cpk", ".afs", ".nau", ".mp4", ".vpk"}:
                raise ValueError(name)
            info = zipfile.ZipInfo(name, (2026, 12, 21, 0, 0, 0))
            archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED,
                             compresslevel=6)
    with zipfile.ZipFile(blob) as z:
        bad = z.testzip()
        if bad:
            raise ValueError(bad)
        print(len(z.infolist()), "payload files", blob.stat().st_size, "bytes", flush=True)


def launcher(work, blob):
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    def build(*opts):
        subprocess.run([csc, "/nologo", "/platform:x64", "/optimize+", "/codepage:65001",
                        "/r:System.Drawing.dll", "/r:System.Windows.Forms.dll",
                        "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll",
                        "/resource:" + str(ROOT / "docs/titulo.png") + ",Arena.Title.png",
                        "/resource:" + str(ROOT / "docs/historia.png") + ",Arena.Story.png",
                        *opts], check=True, cwd=work)
    build("/define:ICON_BUILD", "/target:exe", "/out:IconMaker.exe", WIN / "Artwork.cs")
    subprocess.run([work / "IconMaker.exe", "Arena.ico"], check=True, cwd=work)
    (work / "Identity.cs").write_text(
        'namespace Arena228 { internal static class BuildIdentity { internal const string PayloadHash = "'
        + sha(blob) + '"; } }\n', encoding="ascii")
    build("/target:winexe", "/out:" + PROGRAM, "/win32icon:Arena.ico",
          "/win32manifest:" + str(WIN / "app.manifest"), "/resource:Payload.zip,Arena.Payload",
          "Identity.cs", *sorted(WIN.glob("*.cs")))
    exe = work / PROGRAM
    (work / "SHA256SUMS.txt").write_text(sha(exe) + "  " + PROGRAM + "\n", "ascii")
    print(exe, exe.stat().st_size, sha(exe), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True, help="New, empty build directory")
    parser.add_argument("--core", type=Path, required=True, help="Prebuilt Arena 228 ARM module")
    parser.add_argument("--cache", type=Path, default=ROOT / ".cache")
    opts = parser.parse_args()
    work = opts.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    if any(work.iterdir()):
        parser.error("--work must be empty")
    if os.name != "nt" or os.environ.get("VSCMD_ARG_TGT_ARCH", "").lower() != "x64":
        parser.error("Use an x64 Visual Studio developer command prompt on Windows")
    cache = opts.cache.resolve()
    cache.mkdir(parents=True, exist_ok=True)
    kit = prepare(work, opts.core.resolve(), cache)
    blob = work / "Payload.zip"
    pack(kit, blob)
    launcher(work, blob)


if __name__ == "__main__":
    main()
