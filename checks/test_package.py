from pathlib import Path
import hashlib
import io
import json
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
        self.assertEqual(len(vita.FILES), 202)
        self.assertEqual(set(check_banks.files()[3:]), set(vita.FILES))
        self.assertEqual(len(vita.BANKS), 9)
        self.assertEqual(len(vita.PAYLOAD), 193)
        self.assertEqual(sum(name.startswith(vita.PREFIX + "pieces/") for name in vita.PAYLOAD), 3)
        self.assertEqual(len(check_banks.bank_layout()), 58)
        self.assertTrue(check_banks.title_ok(sfo.make()))
        self.assertIn(b"BLVIT0228", sfo.make())
        self.assertIn(b"02.28", sfo.make())
        self.assertEqual(vita.VPK, "ux0/VPK/Arena228.vpk")
        self.assertEqual(len(set(vita.PACKAGE)), 14)
        self.assertIn(vita.NOTICE, vita.PACKAGE)
        self.assertEqual(vita.sha(vita.member_data(vita.NOTICE)), vita.NOTICE_HASH)
        self.assertEqual(vita.sha(ROOT / vita.POSTER), vita.POSTER_HASH)
        self.assertEqual({k for k in vita.BANKS if k.startswith("bank/")},
                         {"bank/roles227.amv", "bank/links227.amv", "bank/rush227.amv",
                          "bank/poses227.b27"})
        self.assertEqual(vita.member_data(vita.POSTER), ROOT / vita.POSTER)
        self.assertTrue(all(vita.PREFIX + k not in vita.PAYLOAD for k in vita.BANKS))
        for name in vita.PAYLOAD:
            self.assertTrue(name.startswith(vita.PREFIX))
            self.assertNotIn("..", name)
            self.assertNotIn(Path(name).suffix, {".xex", ".sav", ".tro0", ".tro1", ".iso", ".cpk"})

    def test_upgrade_keeps_the_224_external_index(self):
        # The existing card must stay usable after installing just the new VPK.
        # Compare the published index, not a local encoder's MP4 output.
        external = {name: data for name, data in vita.FILES.items() if name not in vita.BANKS}
        encoded = json.dumps(external, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(hashlib.sha256(encoded).hexdigest(),
                         "50f6c6310e7186cac6d8e5f47a67b463fb19b6f09144861defaf3dd514be1d65")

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
        poster = (ROOT / vita.POSTER).read_bytes()
        def sample(corrupt=None, art=poster, absent=False, engine=exe, licenses=(ROOT / vita.NOTICE).read_bytes()):
            blob = io.BytesIO()
            with zipfile.ZipFile(blob, "w") as z:
                z.writestr("eboot.bin", engine)
                z.writestr("sce_sys/param.sfo", sfo.make())
                z.writestr("sce_sys/icon0.png", icon)
                if not absent:
                    z.writestr(vita.POSTER, art)
                z.writestr(vita.NOTICE, licenses)
                for key in vita.BANKS:
                    z.writestr("bank/" + Path(key).name, b"fail" if key == corrupt else b"test")
            blob.seek(0)
            return blob
        with patch.object(vita, "FILES", files), patch.object(vita, "CORE_HASH", hashlib.sha256(exe).hexdigest()):
            vita.check_vpk(sample())
            for key in vita.BANKS:
                with self.subTest(bank=key), self.assertRaisesRegex(ValueError, key):
                    vita.check_vpk(sample(corrupt=key))
            with self.assertRaisesRegex(ValueError, "eboot.bin"):
                vita.check_vpk(sample(engine=b"wrong-engine"))
            with self.assertRaisesRegex(ValueError, "EC228.txt"):
                vita.check_vpk(sample(licenses=b"unexpected"))
            with self.assertRaisesRegex(ValueError, "rewards.rgba"):
                vita.check_vpk(sample(art=b"unexpected"))
            with self.assertRaises(ValueError):
                vita.check_vpk(sample(absent=True))


if __name__ == "__main__":
    unittest.main()
