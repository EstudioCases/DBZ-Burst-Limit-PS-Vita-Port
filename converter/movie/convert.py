"""Convert the four PAL movies from LONG2DATA/SFD locally."""
import argparse
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
EU = ("OPENING", "ENDING", "ENDING2", "ENDING3")
AFS = tuple("MOVIE_%02d" % i for i in range(16))


def run(*args, capture=False):
    return subprocess.run([str(x) for x in args], check=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def pcm_helper(work):
    return HERE / 'aix_pcm.exe'


def unpack(afs, index, target):
    total = afs.stat().st_size
    with afs.open("rb") as f:
        if f.read(8) != b"AFS\0\x10\0\0\0" or not 0 <= index < 16:
            raise ValueError("Unexpected MOVIE.AFS index")
        f.seek(8+index*8)
        offset, length = struct.unpack("<II", f.read(8))
        if offset < 136 or not length or offset+length > total:
            raise ValueError("Invalid AFS extent")
        f.seek(offset)
        with target.open("xb") as out:
            while length:
                chunk = f.read(min(length, 1024*1024))
                if not chunk:
                    raise EOFError("Short MOVIE.AFS read")
                out.write(chunk)
                length -= len(chunk)


def audio(source, work, helper):
    # The stream reported as ADX by mpegps actually contains packetized AIX.
    # Fragment timestamps refer to the PS stream. The AIX carries sample counts.
    aix = work / "sound.aix"
    pcm = work / "sound.pcm"
    run("ffmpeg", "-nostdin", "-v", "error", "-i", source, "-map", "0:a:0",
        "-c:a", "copy", "-bsf:a", "setts=pts=N:dts=N", "-f", "data", "-n", aix)
    run(helper, aix, pcm)
    with aix.open("rb") as f:
        f.seek(40)
        samples, = struct.unpack(">I", f.read(4))
    if pcm.stat().st_size != samples*4:
        raise ValueError("AIX frame count mismatch")
    return pcm


def check(target, sound):
    probe = json.loads(run("ffprobe", "-v", "error", "-show_streams", "-of", "json",
                           target, capture=True))
    video = next(t for t in probe["streams"] if t["codec_type"] == "video")
    if (video["codec_name"], video["profile"], video["level"], video["width"],
        video["height"], video["pix_fmt"]) != ("h264", "Main", 31, 960, 544, "yuv420p"):
        raise ValueError("Video profile mismatch")
    if int(video["nb_frames"]) < 1:
        raise ValueError("Empty video")
    if sound:
        a = next(t for t in probe["streams"] if t["codec_type"] == "audio")
        if (a["codec_name"], a["profile"], a["channels"], a["sample_rate"]) != ("aac", "LC", 2, "48000"):
            raise ValueError("Audio profile mismatch")
    run("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", target, "-map", "0:v:0",
        "-map", "0:a:0?", "-f", "null", "-")
    return int(video["nb_frames"])


def convert(folder, dest, name, helper):
    target = dest / (name + ".mp4")
    if target.exists():
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        work = Path(tmp)
        video = work / "video.mp4"
        extra = []
        if name in EU:
            source = work / "source.sfd"
            shutil.copyfile(folder / "EU" / (name + ".SFD"), source)
            pcm = audio(source, work, helper)
            extra = ["-f", "s16le", "-ar", "48000", "-ac", "2", "-i", pcm, "-map", "1:a:0"]
        else:
            source = work / "movie.sfd"
            unpack(folder / "MOVIE.AFS", AFS.index(name), source)
        # 1280x720 full-screen clips occupy 960x540 plus two black rows on
        # each side. The six wide clips keep their 528:232 aspect ratio.
        height = 422 if name in AFS[10:] else 540
        # All 20 PAL MPEG-1 sequence headers signal 30000/1001. Some PES
        # timestamps repeat in the endings. Recreate the clock from frame
        # number to preserve each decoded picture exactly once.
        vf = ("settb=expr=1/30000,setpts=N*1001,"
              "scale=960:%d:flags=lanczos,setsar=1,pad=960:544:0:%d:black"
              % (height, (544-height)//2))
        inputs, maps = (extra[:-2], extra[-2:]) if extra else ([], [])
        run("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", source,
            *inputs, "-map", "0:v:0", *maps, "-vf", vf, "-r", "30000/1001",
            "-fps_mode", "cfr",
            "-c:v", "libx264", "-profile:v", "main", "-level:v", "3.1", "-pix_fmt", "yuv420p",
            "-preset", "fast", "-crf", "15", "-maxrate", "12M", "-bufsize", "12M",
            "-bf", "2", "-refs", "3", "-threads", "4", "-c:a", "aac", "-ar", "48000",
            "-ac", "2", "-b:a", "192k", "-movflags", "+faststart", "-n", video)
        frames = check(video, name in EU)
        video.rename(target)
        print(name, frames, "frames,", target.stat().st_size, "bytes", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sfd", type=Path, help="PAL LONG2DATA/SFD folder")
    parser.add_argument("out", type=Path)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--all", action="store_true", help="All 20 movies")
    scope.add_argument("--only", choices=EU+AFS, nargs="+", help="Default OPENING")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    selected = EU+AFS if args.all else (args.only or ["OPENING"])
    with tempfile.TemporaryDirectory() as tmp:
        helper = None
        for name in selected:
            if (args.out/(name+".mp4")).exists():
                print(name, "already exists, skipped", flush=True)
                continue
            if name in EU and not helper:
                helper = pcm_helper(Path(tmp))
            convert(args.sfd, args.out, name, helper)


if __name__ == "__main__":
    main()
