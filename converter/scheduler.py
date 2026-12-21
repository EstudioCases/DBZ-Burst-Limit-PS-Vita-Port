"""Run independent asset conversions in a private working directory."""
import concurrent.futures as cf
import os
from pathlib import Path
import subprocess
import sys
import time

from steps import recipe

HERE = Path(__file__).resolve().parent


def environment():
    scratch = HERE.parent / "temp"
    scratch.mkdir(exist_ok=True)
    windows = Path(os.environ["SystemRoot"])
    paths = [HERE.parent / "video", windows / "System32", windows]
    return dict(os.environ, PATH=os.pathsep.join(map(str, paths)), TEMP=str(scratch),
                TMP=str(scratch), NUMBA_NUM_THREADS="2", OMP_NUM_THREADS="1",
                MKL_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", PYTHONUTF8="1",
                PYTHONDONTWRITEBYTECODE="1", NUMBA_CACHE_DIR=str(scratch / "cache"))


def install_models():
    files = sorted((HERE / "build/bvg5").glob("*.bvg"))
    if len(files) != 58:
        raise ValueError(f"{len(files)}/58 BVG5")
    for item in files:
        with item.open("rb") as f:
            if f.read(4) != b"BVG5":
                raise ValueError(item.name)
        os.replace(item, HERE / "build/data" / item.name)


def execute(task, env):
    command = [sys.executable, "-I", "-B", "-u", "-X", "utf8", *task.args]
    log = HERE.parent / "logs" / (task.name + ".log")
    with log.open("ab") as out:
        process = subprocess.run(command, cwd=HERE, stdout=out, env=env, stdin=subprocess.DEVNULL,
                                 stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
    if process.returncode:
        raise RuntimeError(f"{task.name} ({process.returncode})")


def run(source, parallel, workers, progress):
    for directory in ("build/blm", "build/bvg1", "build/bvg2", "build/bvg5",
                      "build/data", "build/pieces", "build/sce_sys", "build/spx",
                      "vita", "tests", "../logs", "../done"):
        (HERE / directory).mkdir(exist_ok=True, parents=True)
    env = environment()
    jobs = recipe(source, workers)
    total = sum(job.weight for job in jobs.values())
    done_dir = HERE.parent / "done"
    done = {key for key in jobs if (done_dir / key).is_file()}
    current = sum(jobs[key].weight for key in done)
    pending = {key: t for key, t in jobs.items() if key not in done}
    active = {}
    errors = []

    # Prefer work on the longest remaining dependency path.
    tails = {}
    def tail(key):
        if key not in tails:
            tails[key] = jobs[key].weight + max((tail(t.name) for t in jobs.values()
                                                 if key in t.requires), default=0)
        return tails[key]

    def report():
        names = [name for name, start in active.values()]
        progress(current, total, names, [jobs[name].group for name in names])

    with cf.ThreadPoolExecutor(max_workers=parallel) as pool:
        while pending or active:
            ready = [key for key, t in pending.items() if done.issuperset(t.requires)]
            for key in sorted(ready, key=tail, reverse=True):
                if errors:
                    break
                if len(active) >= parallel:
                    break
                if key == "actor_mips":
                    install_models()
                item = pending.pop(key)
                active[pool.submit(execute, item, env)] = (key, time.monotonic())
            report()
            if not active:
                if errors:
                    raise RuntimeError("; ".join(errors))
                raise RuntimeError("Dependency error: " + ", ".join(pending))
            finished, _ = cf.wait(active, timeout=5.0, return_when=cf.FIRST_COMPLETED)
            for future in finished:
                key, started = active.pop(future)
                elapsed = time.monotonic() - started
                if future.exception():
                    errors.append(str(future.exception()))
                    print("ERROR", key, future.exception(), flush=True)
                else:
                    (done_dir / key).write_text(f"{elapsed:.2f}\n", encoding="ascii")
                    current += jobs[key].weight
                    done.add(key)
            if errors and not active and not pending:
                raise RuntimeError("; ".join(errors))
    report()
