from pathlib import Path
import hashlib
import io
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1] / "converter"
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import package_vita as vita
import check_banks
import sfo
import video_runtime as media


class PackageChecks(unittest.TestCase):
    def test_manifest(self):
        self.assertEqual(len(vita.FILES), 198)
        self.assertEqual(set(check_banks.files()[3:]), set(vita.FILES))
        self.assertEqual(len(vita.BANKS), 5)
        self.assertEqual(len(vita.PAYLOAD), 193)
        self.assertEqual(sum(name.startswith(vita.PREFIX + "pieces/") for name in vita.PAYLOAD), 3)
        self.assertEqual(len(check_banks.bank_layout()), 58)
        self.assertTrue(check_banks.title_ok(sfo.make()))
        for name in vita.PAYLOAD:
            self.assertTrue(name.startswith(vita.PREFIX))
            self.assertNotIn("..", name)
            self.assertNotIn(Path(name).suffix, {".xex", ".sav", ".tro0", ".tro1", ".iso", ".cpk"})

    def test_animation_inputs_and_final_models_remain_separate(self):
        # A previous build replaced an animation input when a worker still had it open.
        from catalogue import bank_path
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "data").mkdir()
            (root / "bvg5").mkdir()
            working = root / "data/form0_32.bvg"
            working.write_bytes(b"BVG4 work")
            with working.open("rb") as animation:
                selected = bank_path(root, "data/form0_32.bvg")
                self.assertEqual(selected, root / "bvg5/form0_32.bvg")
                selected.write_bytes(b"BVG5 final")
                self.assertEqual(animation.read(), b"BVG4 work")
                self.assertEqual(selected.read_bytes(), b"BVG5 final")
            self.assertEqual(bank_path(root, "data/faces.bin"), root / "data/faces.bin")

    def test_selected_destination_is_not_replaced(self):
        import runner
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first = runner.ready_path(root)
            first.mkdir()
            next_folder = runner.ready_path(root)
            self.assertNotEqual(first, next_folder)
            with self.assertRaises(FileExistsError):
                vita.assemble(None, first, lambda *args: None)

    def test_local_video_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video = root / "assets"
            video.mkdir()
            work = root / "work"
            work.mkdir()
            with self.assertRaisesRegex(media.VideoError, "offline"):
                media.prepare(work, video, True, lambda *args: None)
            f = video / media.ARCHIVE
            f.write_bytes(b"not the expected ZIP")
            with self.assertRaisesRegex(media.VideoError, "checksum"):
                media.prepare(work, video, True, lambda *args: None)

    def test_package_checker_detects_changes(self):
        exe = b"synthetic-engine"
        icon = b"\x89PNG\r\n\x1a\n" + bytes(8) + struct.pack(">IIBB", 128, 128, 8, 3)
        files = {path: (4, hashlib.sha256(b"test").hexdigest()) for path in vita.BANKS}
        def sample(corrupt=False):
            blob = io.BytesIO()
            with zipfile.ZipFile(blob, "w") as z:
                z.writestr("eboot.bin", exe)
                z.writestr("sce_sys/param.sfo", sfo.make())
                z.writestr("sce_sys/icon0.png", icon)
                for i, key in enumerate(vita.BANKS):
                    z.writestr("bank/" + Path(key).name, b"fail" if corrupt and i == 2 else b"test")
            blob.seek(0)
            return blob
        with patch.object(vita, "FILES", files), patch.object(vita, "CORE_HASH", hashlib.sha256(exe).hexdigest()):
            vita.check_vpk(sample())
            with self.assertRaises(ValueError):
                vita.check_vpk(sample(True))


if __name__ == "__main__":
    unittest.main()
