"""Read the ten supported PAL files. No code from the input is ever executed."""
import hashlib
import json
from pathlib import Path
import struct

MANIFEST = json.loads((Path(__file__).parent / "index/pal.json").read_bytes())
TOTAL = sum(spec[0] for spec in MANIFEST.values())
SECTOR = 2048
MAGIC = b"MICROSOFT*XBOX*MEDIA"
CHUNK = 4 * 1024 * 1024


class InputError(ValueError):
    def __init__(self, code, name=""):
        self.code, self.name = code, str(name)
        super().__init__(code, self.name)


class Volume:
    """Bounded, read-only view over a plain XDVDFS data partition."""
    def __init__(self, stream, length):
        self.stream, self.length = stream, length
        self.directories = {}

    def read_at(self, offset, count):
        if not (0 <= offset <= self.length - count and 0 <= count <= CHUNK):
            raise InputError("image")
        self.stream.seek(offset)
        part = self.stream.read(count)
        if len(part) != count:
            raise InputError("image")
        return part

    def partitions(self):
        tried = set()
        for start in (0, 0xFD90000, 0x2080000, 0x18300000):
            offset = start + 32 * SECTOR
            if offset + SECTOR <= self.length:
                tried.add(offset)
                if self.read_at(offset, len(MAGIC)) == MAGIC:
                    yield offset
        # The filesystem may be preceded by a different size video partition.
        limit = min(self.length, 512 * 1024 * 1024)
        for offset in range(32 * SECTOR, limit, CHUNK):
            block = self.read_at(offset, min(CHUNK, limit - offset))
            pos = block.find(MAGIC)
            while pos >= 0:
                if pos % SECTOR == 0 and offset + pos not in tried:
                    yield offset + pos
                pos = block.find(MAGIC, pos + SECTOR if pos % SECTOR == 0 else pos + 1)

    def table(self, location):
        if location in self.directories:
            return self.directories[location]
        sector, length = location
        if not (14 <= length <= CHUNK):
            raise InputError("image")
        raw = self.read_at(self.base + sector * SECTOR, length)
        nodes = [0]
        seen, result = set(), {}
        while nodes:
            pos = nodes.pop()
            if pos in seen or pos + 14 > length or len(seen) >= 65536:
                raise InputError("image")
            seen.add(pos)
            left, right, start, size, flags, n = struct.unpack_from("<HHIIBB", raw, pos)
            if not n or pos + 14 + n > length:
                raise InputError("image")
            for child in (left, right):
                if child not in (0, 65535):
                    nodes.append(4 * child)
            key = raw[pos + 14:pos + 14 + n].lower()
            if key in result:
                raise InputError("image")
            result[key] = (bool(flags & 16), start, size)
        self.directories[location] = result
        return result

    def entries(self):
        for number, offset in enumerate(self.partitions()):
            if number >= 128:
                break
            desc = self.read_at(offset, SECTOR)
            if desc[-len(MAGIC):] != MAGIC:
                continue
            self.base = offset - 32 * SECTOR
            self.directories.clear()
            root = struct.unpack_from("<II", desc, 20)
            try:
                table = self.table(root)
            except InputError:
                continue
            if b"long2data" not in table:
                continue
            results = {}
            for name, (expected, _) in MANIFEST.items():
                current = root
                parts = name.lower().encode("ascii").split(b"/")
                for i, part in enumerate(parts):
                    record = self.table(current).get(part)
                    if record is None or record[0] != (i < len(parts) - 1):
                        raise InputError("missing", name)
                    current = record[1:]
                start, size = current
                absolute = self.base + SECTOR * start
                if size != expected or absolute + size > self.length:
                    raise InputError("edition", name)
                results[name] = absolute
            return results
        raise InputError("image")


def locate(path):
    if path.is_file() and path.suffix.lower() in {".iso", ".xiso"}:
        return path
    if path.is_file() and path.name.lower() in ("default.xex", "long2data_eu.cpk"):
        path = path.parent
    if path.name.lower() == "long2data":
        path = path.parent
    if (path / "default.xex").is_file() or (path / "LONG2DATA").is_dir():
        return path
    if path.is_dir():
        choices = [item for item in path.iterdir() if item.is_dir() and
                   (item / "default.xex").is_file() and (item / "LONG2DATA").is_dir()]
        if len(choices) == 1:
            return choices[0]
    raise InputError("folder")


def verify(source, snapshot=None, progress=lambda x, n, s: None):
    """Optionally make a local snapshot of the nine data files, never of the XEX."""
    source = locate(Path(source).resolve())
    count = 0

    def consume(stream, name):
        nonlocal count
        size, expected = MANIFEST[name]
        dest = None
        # Destination paths only come from the bundled manifest.
        if snapshot is not None and name.startswith("LONG2DATA/"):
            target = snapshot / name
            target.parent.mkdir(parents=True, exist_ok=True)
            dest = target.open("xb")
        try:
            digest = hashlib.sha256()
            while size:
                part = stream.read(min(size, CHUNK))
                if not part:
                    raise InputError("short", name)
                digest.update(part)
                if dest:
                    dest.write(part)
                size -= len(part)
                count += len(part)
                progress(count, TOTAL, name)
            if digest.hexdigest() != expected:
                raise InputError("edition", name)
        finally:
            if dest is not None:
                dest.close()

    if source.is_file():
        with source.open("rb") as stream:
            entries = Volume(stream, source.stat().st_size).entries()
            for name, offset in entries.items():
                stream.seek(offset)
                consume(stream, name)
    else:
        for name, (expected, _) in MANIFEST.items():
            item = source / name
            if not item.is_file():
                raise InputError("missing", name)
            if item.stat().st_size != expected:
                raise InputError("edition", name)
        for name in MANIFEST:
            with (source / name).open("rb") as stream:
                consume(stream, name)
    return source
