"""Read Burst Limit PAL CPK 2.2/2.3 files directly, without modifying or unpacking the source tree."""
from __future__ import annotations

import argparse
import csv
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO


def utf_rows(data: bytes) -> list[dict]:
    """Parse a plain CRI @UTF table. Blob columns hold slices of the data area."""
    if len(data) < 32 or data[:4] != b"@UTF":
        raise ValueError("Expected plain @UTF table")
    size, rows, strings, blobs, _, count, width, n = struct.unpack_from(">5IHHI", data, 4)
    end, rows, strings, blobs = (v + 8 for v in (size, rows, strings, blobs))
    if not (32 <= rows <= rows + n * width <= strings <= blobs <= end <= len(data)) or n > 1_000_000:
        raise ValueError("Invalid @UTF bounds")

    def getstr(pos):
        start = strings + pos
        return data[start:data.index(b"\x00", start, blobs)].decode("cp932")

    def value(kind, at, limit):
        if kind >= 12:
            raise ValueError("Unsupported @UTF field")
        fmt = ">" + ("B", "b", "H", "h", "I", "i", "Q", "q", "f", "d", "I", "II")[kind]
        stop = at + struct.calcsize(fmt)
        if stop > limit:
            raise ValueError("Truncated @UTF field")
        v = struct.unpack_from(fmt, data, at)
        if kind == 10:
            return getstr(v[0]), stop
        if kind == 11:
            start = blobs + v[0]
            if start + v[1] > end:
                raise ValueError("Truncated @UTF blob")
            return data[start:start + v[1]], stop
        return v[0], stop

    cursor = 32
    constants, fields = {}, []
    for _ in range(count):
        if cursor + 5 > rows:
            raise ValueError("Truncated @UTF schema")
        flags, key = struct.unpack_from(">BI", data, cursor)
        cursor += 5
        col = getstr(key)
        kind, mode = flags & 15, flags >> 4
        if mode == 1:
            constants[col] = None
        elif mode == 3:
            constants[col], cursor = value(kind, cursor, rows)
        elif mode == 5:
            fields.append((col, kind))
        else:
            raise ValueError("Unknown @UTF storage mode")
    items = []
    for i in range(n):
        pos = rows + width * i
        stop = pos + width
        record = constants.copy()
        for col, kind in fields:
            record[col], pos = value(kind, pos, stop)
        if pos != stop:
            raise ValueError("Inconsistent @UTF row size")
        items.append(record)
    return items


def _table(f: BinaryIO, offset: int, tag: bytes) -> list[dict]:
    f.seek(offset)
    header = f.read(16)
    if len(header) != 16 or header[:4] != tag:
        raise ValueError(f"Expected {tag!r} chunk at {offset}")
    size = struct.unpack_from("<Q", header, 8)[0]
    if not 32 <= size <= 32 * 1024 * 1024:
        raise ValueError("Invalid CPK metadata size")
    return utf_rows(f.read(size))


def crilayla(src: bytes, size: int) -> bytes:
    """Reverse LZ stream, including the legacy all-zero magic present in this PAL disc."""
    if len(src) < 272 or src[:8] not in (b"\x00" * 8, b"CRILAYLA"):
        raise ValueError("Unsupported CPK compression")
    length, packed = struct.unpack_from("<II", src, 8)
    if size != length + 256 or size > 64 * 1024 * 1024 or len(src) != packed + 272:
        raise ValueError("Bad CRILAYLA size")
    out = bytearray(size)
    out[:256] = src[-256:]
    cursor = packed + 16
    bits = 0
    available = 0

    def get(n):
        nonlocal bits, available, cursor
        while available < n:
            cursor -= 1
            if cursor < 16:
                raise ValueError("Truncated CRILAYLA stream")
            bits = (bits << 8) | src[cursor]
            available += 8
        available -= n
        value = bits >> available
        bits &= (1 << available) - 1
        return value

    pos = size
    while pos > 256:
        if not get(1):
            pos -= 1
            out[pos] = get(8)
            continue
        distance = get(13) + 3
        run = 3
        for width in (2, 3, 5):
            n = get(width)
            run += n
            if n < (1 << width) - 1:
                break
        else:
            n = 255
            while n == 255:
                n = get(8)
                run += n
        if pos + distance > size or pos - run < 256:
            raise ValueError("Invalid CRILAYLA back-reference")
        if run <= distance:
            out[pos - run:pos] = out[pos + distance - run:pos + distance]
        else:
            pattern = out[pos:pos + distance]
            out[pos - run:pos] = (pattern * ((run + distance - 1) // distance))[-run:]
        pos -= run
    return bytes(out)


@dataclass(frozen=True)
class Entry:
    path: str
    offset: int
    packed_size: int
    size: int

    @property
    def compressed(self):
        return self.size != self.packed_size


class Cpk:
    def __init__(self, path):
        self.path = Path(path)
        with self.path.open("rb") as f:
            self.header, = _table(f, 0, b"CPK ")
            self.rows = _table(f, self.header["TocOffset"], b"TOC ")
        base = self.header["ContentOffset"]
        if not 16 <= base < self.header["TocOffset"] < self.path.stat().st_size:
            raise ValueError("Expected data followed by TOC")
        self.entries = {}
        for row in self.rows:
            name = "/".join(filter(None, (row["DirName"], row["FileName"])))
            e = Entry(name, base + row["FileOffset"], row["FileSize"], row["ExtractSize"])
            if not (0 < e.packed_size <= e.size <= 64 * 1024 * 1024 and
                    base <= e.offset <= self.header["TocOffset"] - e.packed_size):
                raise ValueError(f"Invalid CPK entry {name}")
            if name in self.entries:
                raise ValueError(f"Duplicate CPK entry {name}")
            self.entries[name] = e
        if len(self.entries) != self.header["Files"]:
            raise ValueError("CPK entry count mismatch")

    def read(self, name: str) -> bytes:
        e = self.entries[name]
        with self.path.open("rb") as f:
            f.seek(e.offset)
            raw = f.read(e.packed_size)
        if len(raw) != e.packed_size:
            raise ValueError(f"Truncated CPK entry {name}")
        return crilayla(raw, e.size) if e.compressed else raw

    def manifest(self, path):
        with Path(path).open("w", newline="", encoding="utf-8") as file:
            csvfile = csv.writer(file)
            csvfile.writerow(("archive", "path", "extension", "offset", "packed_size", "size", "compression"))
            for entry in self.entries.values():
                csvfile.writerow((self.path.name, entry.path, Path(entry.path).suffix,
                                  entry.offset, entry.packed_size, entry.size,
                                  "CRILAYLA" if entry.compressed else "none"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--manifest", type=Path, help="Write CSV index, offsets from start of CPK")
    parser.add_argument("--read", metavar="ENTRY", help="Exact entry path with forward slashes")
    parser.add_argument("--out", type=Path, help="Create a new file from --read")
    args = parser.parse_args()
    if bool(args.out) != bool(args.read):
        parser.error("--out and --read must be used together")
    cpk = Cpk(args.archive)
    if args.manifest:
        if args.manifest.exists():
            parser.error("Choose a new manifest path")
        cpk.manifest(args.manifest)
    if args.read:
        data = cpk.read(args.read)
        with args.out.open("xb") as file:
            file.write(data)
    if not args.manifest and not args.read:
        for name in cpk.entries:
            print(name)


if __name__ == "__main__":
    main()
