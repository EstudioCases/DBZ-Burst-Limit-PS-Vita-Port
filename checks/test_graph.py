from graphlib import TopologicalSorter
from pathlib import Path
import sys
import unittest

CONVERTER = Path(__file__).resolve().parents[1] / "converter"
sys.path.insert(0, str(CONVERTER))
import steps


class GraphChecks(unittest.TestCase):
    def setUp(self):
        self.source = Path("Mi copia con espacios y ñ")
        self.tasks = steps.recipe(self.source, 2)
        self.deps = {name: set(task.requires) for name, task in self.tasks.items()}

    def test_graph(self):
        self.assertEqual(len(self.tasks), 160)
        order = list(TopologicalSorter(self.deps).static_order())
        self.assertEqual(set(order), set(self.tasks))
        for key in order:
            task = self.tasks[key]
            self.assertTrue((CONVERTER / task.args[0]).is_file(), task.args[0])
            self.assertGreater(task.weight, 0)
            for arg in task.args:
                self.assertNotIn(arg, ("--image", "--pal", "pal.bin"))
                self.assertFalse(arg.lower().endswith(".xex"))
        self.assertEqual(self.tasks["pack_fighters"].args[1],
                         str(self.source / "LONG2DATA/LONG2DATA_EU.CPK"))

    def test_consumers_wait_for_assets(self):
        def parents(key):
            direct = self.deps[key]
            return direct.union(*(parents(name) for name in direct))
        for key in ("drama_direct", "pack_tutorial_movie", "pack_piece_movie"):
            self.assertIn("share_poses", parents(key))
        for name in ("live_cards219", "pack_tutorial_movie", "contest_motion213", "pack_piece_movie"):
            self.assertIn("faces", parents(name))
        self.assertIn("materials", parents("actor_mips"))
        self.assertIn("combo_motion", parents("flow_mesh"))
        self.assertIn("compact_banks", parents("actor_mips"))
        for name in ("pack_poses", "half_cam", "alt", "actor_mips"):
            self.assertIn(name, parents("gaze"))
        for name in ("pack_battle", "pack_rocket", "pack_form_audio"):
            self.assertIn(name, parents("pack_ki_audio206"))
        self.assertIn("stage198", parents("stage_motion"))
        self.assertIn("pack_basic", parents("poses227"))
        self.assertIn("pack_throws", parents("roles227"))
        self.assertIn("combo_motion", parents("links227"))
        self.assertIn("links227", parents("rush227"))


if __name__ == "__main__":
    unittest.main()
