"""Minimal media fixtures and integrity checks. No game files needed."""
import io
import hashlib
from pathlib import Path
import struct
import unittest
from unittest.mock import patch
import tempfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "converter"))
import pal_input as pal


def sample(output, files, prefix=0):
    """Write a small, unprotected filesystem with a linked directory for each folder."""
    tree = {}
    for key, file in files.items():
        node = tree
        *dirs, name = key.split("/")
        for item in dirs:
            node = node.setdefault(item, {})
        node[name] = file
    sector = 34

    def write_node(node):
        nonlocal sector
        start = sector
        output.seek(prefix + sector * pal.SECTOR)
        if isinstance(node, dict):
            sector += 1
            buffer = bytearray(b"\xff" * pal.SECTOR)
            position = 0
            for i, (name, value) in enumerate(sorted(node.items(), key=lambda pair: pair[0].lower())):
                raw = name.upper().encode("ascii")
                nextpos = (position + 14 + len(raw) + 3) & ~3
                right = 0 if i == len(node) - 1 else nextpos // 4
                entry, size = write_node(value)
                struct.pack_into("<HHIIBB", buffer, position, 0, right, entry, size,
                                 16 if isinstance(value, dict) else 32, len(raw))
                buffer[position+14:position+14+len(raw)] = raw
                position = nextpos
            output.seek(prefix + start * pal.SECTOR)
            output.write(buffer)
            size = len(buffer)
        else:
            if isinstance(node, Path):
                import shutil
                size = node.stat().st_size
                with node.open("rb") as stream:
                    shutil.copyfileobj(stream, output, 1024 * 1024)
            else:
                size = output.write(node)
            sector += (size + pal.SECTOR - 1) // pal.SECTOR
            output.write(bytes(-size % pal.SECTOR))
        return start, size

    if prefix:
        output.seek(prefix - 1)
        output.write(b"\x00")
    root, size = write_node(tree)
    output.seek(prefix + 32 * pal.SECTOR)
    output.write(pal.MAGIC + struct.pack("<II", root, size))
    output.seek(prefix + 33 * pal.SECTOR - len(pal.MAGIC))
    output.write(pal.MAGIC)


class PALTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.files = {"default.xex": b"test", "LONG2DATA/clip": b"abc",
                      "LONG2DATA/SFD/EU/a.sfd": b"fmt" * 800}
        self.manifest = {n: [len(v), hashlib.sha256(v).hexdigest()] for n, v in self.files.items()}
        for name, data in self.files.items():
            dest = self.root / "Game" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        p = patch.object(pal, "MANIFEST", self.manifest)
        p.start()
        self.addCleanup(p.stop)

    def test_select_directory(self):
        for part in ("", "Game", "Game/default.xex", "Game/LONG2DATA"):
            self.assertEqual(pal.verify(self.root / part), self.root / "Game")

    def test_missing_and_modified(self):
        f = self.root / "Game/default.xex"
        f.write_bytes(b"TEST")
        with self.assertRaisesRegex(pal.InputError, "edition"):
            pal.verify(self.root)
        f.rename(self.root / "unrelated")
        with self.assertRaisesRegex(pal.InputError, "missing"):
            pal.verify(self.root / "Game")

    def test_partition_and_copy(self):
        for i, prefix in enumerate((0, 7 * pal.SECTOR)):
            dest = self.root / ("snapshot" + str(i))
            image = self.root / "sample.iso"
            with image.open("wb") as stream:
                sample(stream, self.files, prefix)
            pal.verify(image, dest)
            self.assertFalse((dest / "default.xex").exists())
            for key, data in self.files.items():
                if key != "default.xex":
                    self.assertEqual((dest / key).read_bytes(), data)
            with self.assertRaises(FileExistsError):
                pal.verify(image, dest)

    def test_invalid_images(self):
        buf = io.BytesIO()
        sample(buf, self.files)
        image = buf.getvalue()
        for bad in (b"", image[:10000], image[:34 * pal.SECTOR], image[:-2048]):
            with self.assertRaises(pal.InputError):
                pal.Volume(io.BytesIO(bad), len(bad)).entries()
        corrupt = bytearray(image)
        # Node 2 points at itself.
        second, = struct.unpack_from("<H", corrupt, 34 * pal.SECTOR + 2)
        struct.pack_into("<H", corrupt, 34 * pal.SECTOR + 4 * second + 2, second)
        with self.assertRaises(pal.InputError):
            pal.Volume(io.BytesIO(corrupt), len(corrupt)).entries()


if __name__ == "__main__":
    unittest.main()
