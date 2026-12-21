"""Download a pinned FFmpeg distribution, or use the same local archive."""
import hashlib
import http.client
from pathlib import Path
import shutil
import ssl
import time
import urllib.error
import urllib.request
import zipfile

ARCHIVE = "ffmpeg-9.1-essentials_build.zip"
URL = "https://github.com/GyanD/codexffmpeg/releases/download/9.1/" + ARCHIVE
SIZE = 119467219
SHA = "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"
PROGRAMS = {
    "ffmpeg.exe": "ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07",
    "ffprobe.exe": "df0199f606faa88e9ad192732a7c3987acfb647663534c297772e17730611a08",
}


class VideoError(RuntimeError):
    pass


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download(target, progress):
    for attempt in range(3):
        try:
            request = urllib.request.Request(URL, headers={"User-Agent": "EstudioCases-Arena/2.24"})
            context = ssl.create_default_context()
            with urllib.request.urlopen(request, timeout=55, context=context) as response:
                if not response.url.startswith("https://"):
                    raise VideoError("https")
                received = 0
                with target.open("wb") as file:
                    while True:
                        block = response.read(1024 * 512)
                        if not block:
                            break
                        received += len(block)
                        if received > SIZE:
                            raise VideoError("size")
                        file.write(block)
                        progress(received, SIZE)
                if received != SIZE:
                    raise http.client.IncompleteRead(b"", SIZE - received)
                return
        except (OSError, urllib.error.URLError, http.client.HTTPException) as exc:
            if attempt == 2:
                raise VideoError("download") from exc
            time.sleep(2 + attempt)


def prepare(work, external, offline, progress):
    video = work / "video"
    video.mkdir(exist_ok=True)
    if all((video / f).is_file() and sha(video / f) == h for f, h in PROGRAMS.items()):
        progress(SIZE, SIZE)
        return
    archive = external / ARCHIVE
    if not archive.is_file():
        archive = work / ARCHIVE
        if not archive.is_file() or archive.stat().st_size != SIZE or sha(archive) != SHA:
            if offline:
                raise VideoError("offline")
            progress(0, SIZE)
            download(archive, progress)
    if archive.stat().st_size != SIZE or sha(archive) != SHA:
        raise VideoError("checksum")
    with zipfile.ZipFile(archive) as source:
        for name, expected in PROGRAMS.items():
            member, = [f for f in source.namelist() if f.endswith("/bin/" + name)]
            program = video / name
            with source.open(member) as src, program.open("wb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
            if sha(program) != expected:
                raise VideoError("checksum")
    progress(SIZE, SIZE)
