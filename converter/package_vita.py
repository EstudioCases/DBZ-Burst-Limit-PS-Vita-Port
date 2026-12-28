"""Assemble the VitaShell layout and verify the external and installed banks."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import stat
import struct
import subprocess
import zipfile

from catalogue import bank_path

HERE = Path(__file__).resolve().parent
WORK = HERE.parent
BUILD = HERE / "build"
FILES = json.loads((HERE / "index/banks.json").read_bytes())
NATIVE = WORK / "core/arena228.arm"
CORE_HASH = "852cce50e026d9b030e9aacc34ae3ad292583db860218dce98be632bc288c3cc"
NOTICE = "licenses/EC228.txt"
NOTICE_HASH = "833adb1f9fa96ae457f8023bea4187aff5a0be7d60c57d2db3c9858697512e84"
POSTER = "art/rewards.rgba"
POSTER_HASH = "13c2e507fc516b03b2dc5791ca9bace6f119d71c8f8ca22ca475dd1903be0348"
BANKS = ("bank/poses227.b27", "bank/links227.amv", "bank/rush227.amv", "bank/roles227.amv",
         "data/crush219.amv", "data/ki219.nau", "data/ult_motion217.amv",
         "pieces/cards219.bin", "pieces/carddub219.nau")
MOVIES = {"OPENING.mp4": 2878, "ENDING.mp4": 7642, "ENDING2.mp4": 7642, "ENDING3.mp4": 7612}
VPK = "ux0/VPK/Arena228.vpk"
PREFIX = "ux0/data/BL216/"
PAYLOAD = [PREFIX + name for name in sorted(FILES) if name not in BANKS]
PACKAGE = ["eboot.bin", "sce_sys/param.sfo", "sce_sys/icon0.png", POSTER, NOTICE] + [
    "bank/" + Path(name).name for name in BANKS]


def sha(file):
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def make_shell(source):
    from PIL import Image, ImageOps
    from cpk import Cpk
    from ntxr import surfaces
    from sfo import make
    sysdir = BUILD / "sce_sys"
    sysdir.mkdir(parents=True, exist_ok=True)
    (sysdir / "param.sfo").write_bytes(make())
    # Read the portrait from the local disc. The Windows application ships no icon from the disc.
    archive = Cpk(source / "LONG2DATA/LONG2DATA_EU.CPK")
    texture = next(iter(surfaces(archive.read("PAC/CMN/FIX/BUFAC/BUFAC_GOK.NUT"))))
    face = ImageOps.fit(texture.pixels(), (128, 128), method=Image.Resampling.LANCZOS)
    icon = Image.new("RGB", (128, 128), (239, 117, 18))
    icon.paste(face, mask=face.getchannel("A"))
    icon.quantize(colors=256).save(sysdir / "icon0.png", optimize=True, bits=8)


def check_movie(file):
    out = subprocess.check_output([WORK / "video/ffprobe.exe", "-v", "error", "-show_streams",
                                   "-of", "json", file], creationflags=subprocess.CREATE_NO_WINDOW)
    tracks = json.loads(out)["streams"]
    v, a = tracks
    if not (v["codec_name"] == "h264" and v["width"] == 960 and v["height"] == 544 and
            v.get("profile") == "Main" and v.get("level") == 31 and v["pix_fmt"] == "yuv420p"
            and v["r_frame_rate"] == "30000/1001" and int(v["nb_frames"]) == MOVIES[file.name]
            and a["codec_name"] == "aac" and int(a["sample_rate"]) == 48000
            and a["channels"] == 2 and abs(float(a["duration"]) - float(v["duration"])) < 3):
        raise ValueError(file.name)


def verify_payload():
    from check_banks import validate_assets
    if (len(FILES) != 202 or len(PAYLOAD) != 193 or sha(NATIVE) != CORE_HASH
            or sha(HERE / POSTER) != POSTER_HASH):
        raise ValueError("Arena 228")
    for name in MOVIES:
        check_movie(BUILD / "data" / name)
    validate_assets()


def member_data(name):
    if name == "eboot.bin":
        return NATIVE
    if name in (POSTER, NOTICE):
        return HERE / name
    if name.startswith("sce_sys/"):
        return BUILD / name
    return BUILD / next(key for key in BANKS if Path(key).name == Path(name).name)


def write_vpk(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "x", allowZip64=False) as archive:
        for name in PACKAGE:
            info = zipfile.ZipInfo(name, (2026, 12, 28, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, member_data(name).read_bytes(),
                             compress_type=zipfile.ZIP_DEFLATED, compresslevel=5)
    check_vpk(path)


def check_vpk(path):
    from sfo import make
    with zipfile.ZipFile(path) as archive:
        if archive.namelist() != PACKAGE:
            raise ValueError("Unexpected VPK layout")
        if hashlib.sha256(archive.read("eboot.bin")).hexdigest() != CORE_HASH:
            raise ValueError("eboot.bin")
        if archive.read("sce_sys/param.sfo") != make():
            raise ValueError("param.sfo")
        icon = archive.read("sce_sys/icon0.png")
        if icon[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack_from(">IIBB", icon, 16) != (128, 128, 8, 3):
            raise ValueError("icon0.png")
        if hashlib.sha256(archive.read(POSTER)).hexdigest() != POSTER_HASH:
            raise ValueError(POSTER)
        if hashlib.sha256(archive.read(NOTICE)).hexdigest() != NOTICE_HASH:
            raise ValueError(NOTICE)
        for key in BANKS:
            member = "bank/" + Path(key).name
            if archive.getinfo(member).file_size != FILES[key][0]:
                raise ValueError(key)
            with archive.open(member) as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if actual != FILES[key][1]:
                raise ValueError(key)


def verify_result(folder, progress):
    listing = (folder / "SHA256SUMS.txt").read_text("ascii").splitlines()
    expected = [VPK, *PAYLOAD, "LEEME.txt"]
    if len(listing) != len(expected):
        raise ValueError("SHA256SUMS.txt")
    check_vpk(folder / VPK)
    for i, (row, name) in enumerate(zip(listing, expected)):
        digest, stored = row.split("  ", 1)
        if name != stored or sha(folder / name) != digest:
            raise ValueError(name)
        progress(i + 1, len(listing), name)


def assemble(source, destination, progress):
    if destination.exists():
        raise FileExistsError(destination)
    make_shell(source)
    progress(0, 100, "banks")
    verify_payload()
    stage = WORK / "ready"
    stage.mkdir(exist_ok=True)
    vpk = stage / VPK
    if vpk.exists():
        check_vpk(vpk)
    else:
        tmp = stage / "building.vpk"
        if tmp.exists():
            tmp.rename(stage / ("incomplete-" + os.urandom(5).hex() + ".vpk"))
        write_vpk(tmp)
        vpk.parent.mkdir(parents=True, exist_ok=True)
        tmp.rename(vpk)
    manifest = [sha(vpk) + "  " + VPK]
    progress(16, 100, "VPK")
    total = sum(FILES[n[len(PREFIX):]][0] for n in PAYLOAD)
    count = 0
    for target in PAYLOAD:
        name = target[len(PREFIX):]
        source_file, output_file = bank_path(BUILD, name), stage / target
        size, expected = FILES[name]
        output_file.parent.mkdir(parents=True, exist_ok=True)
        if not output_file.exists():
            try:
                os.link(source_file, output_file)
            except OSError:
                shutil.copyfile(source_file, output_file)
        actual = sha(output_file)
        if not name.endswith(".mp4") and output_file.stat().st_size != size:
            raise ValueError(name)
        if actual != expected and not name.endswith(".mp4"):
            print("VARIANT", name, actual, flush=True)
        manifest.append(actual + "  " + target)
        count += size
        progress(16 + int(84 * count / total), 100, name)
    shutil.copyfile(HERE / "install.txt", stage / "LEEME.txt")
    manifest.append(sha(stage / "LEEME.txt") + "  LEEME.txt")
    (stage / "SHA256SUMS.txt").write_text("\n".join(manifest) + "\n", "ascii", newline="\n")
    # Windows refuses to replace an existing directory. Publish only a complete result.
    stage.rename(destination)
