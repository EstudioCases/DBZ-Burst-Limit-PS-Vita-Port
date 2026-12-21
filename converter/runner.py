"""Internal entry point invoked by the Windows application."""
import argparse
import ctypes
import os
from pathlib import Path
import shutil
import sys
import time
import traceback

import pal_input
import package_vita
import scheduler
import video_runtime

WORK = Path(__file__).resolve().parents[1]
GIB = 1024 ** 3


def signal(tag, percent=0, info=""):
    safe = str(info).replace("|", " ").replace("\r", " ").replace("\n", " ")[:1024]
    print(f"ARENA|{tag}|{max(0, min(1000, int(percent)))}|{safe}", flush=True)


def meter(tag, start, span):
    previous = -1
    def update(count, total, name=""):
        nonlocal previous
        value = int(start + count * span / total)
        if value != previous:
            signal(tag, value, name)
            previous = value
    return update


def ready_path(parent):
    target = parent / "BurstLimitVita"
    n = 2
    while target.exists():
        target = parent / f"BurstLimitVita-{n}"
        n += 1
    return target


def capacity():
    # Keep memory pressure bounded on lower-spec PCs.
    class Memory(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                    ("total", ctypes.c_uint64), ("free", ctypes.c_uint64),
                    ("rest", ctypes.c_uint64 * 5)]
    memory = Memory()
    memory.length = ctypes.sizeof(memory)
    available = 4
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
        available = memory.free / GIB
    cpus = os.cpu_count() or 2
    if available >= 16 and cpus >= 12:
        return 4, 3
    if available >= 10 and cpus >= 8:
        return 3, 2
    if available >= 6 and cpus >= 4:
        return 2, 2
    return 1, 1


def process(args):
    source = args.source.resolve()
    if args.mode == "verify":
        package_vita.verify_result(source, meter("verify", 30, 960))
        signal("verified", 1000, source)
        return
    if args.mode == "check":
        pal_input.verify(source, progress=meter("input", 30, 960))
        signal("valid", 1000)
        return
    destination = args.output.resolve()
    actual = pal_input.locate(source)
    if actual.is_dir() and destination.is_relative_to(actual):
        raise pal_input.InputError("separate")
    if len(str(WORK)) > 150:
        raise pal_input.InputError("long")
    required = 36 if args.ntfs else 48
    if shutil.disk_usage(destination).free < required * GIB:
        raise pal_input.InputError("space", required)
    from PIL import ImageFont
    for font in ("impact.ttf", "arialbd.ttf"):
        try:
            ImageFont.truetype(font, 24)
        except OSError as exc:
            raise pal_input.InputError("font", font) from exc
    snapshot = WORK / "source"
    pal_input.verify(source, snapshot, meter("input", 30, 94))
    video_runtime.prepare(WORK, args.external, args.offline, meter("video", 124, 56))
    active = None
    def progress(done, total, names, groups):
        nonlocal active
        status = (round(180 + 680 * done / total), ",".join(dict.fromkeys(groups)))
        if status != active:
            signal("convert", status[0], status[1])
            active = status
        print(time.strftime("%H:%M:%S"), len(names), *names, flush=True)
    lanes, workers = capacity()
    print("Parallel jobs", lanes, "workers", workers, flush=True)
    scheduler.run(snapshot, lanes, workers, progress)
    target = ready_path(destination)
    package_vita.assemble(snapshot, target, meter("pack", 860, 139))
    signal("complete", 1000, target)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("build", "check", "verify"))
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("external", type=Path)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--ntfs", action="store_true")
    args = parser.parse_args()
    try:
        process(args)
        return 0
    except pal_input.InputError as e:
        signal("error", 0, e.code + "," + e.name)
        return 3
    except video_runtime.VideoError as e:
        traceback.print_exc()
        signal("error", 0, "video," + str(e))
        return 4
    except OSError as e:
        traceback.print_exc()
        signal("error", 0, "space,48" if e.errno == 28 else "io," + Path(e.filename or "").name)
        return 5
    except Exception as e:
        traceback.print_exc()
        signal("error", 0, "process," + str(e)[:150])
        return 6


if __name__ == "__main__":
    sys.exit(main())
