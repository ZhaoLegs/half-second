import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import action_check
import pick_scenes


class ScenePickerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenes = json.loads(pick_scenes.CATALOG.read_text(encoding="utf-8"))

    def test_catalog(self):
        for scene in self.scenes:
            with self.subTest(scene=scene["id"]):
                for key in ("place", "framing", "inspect"):
                    self.assertTrue(scene[key].strip())
                self.assertEqual(action_check.review(scene), [])
                if scene["angle"] in ("肩后", "侧后") or scene["hold"] == "离手":
                    self.assertEqual(scene["action_plan"]["visible"], "front")

    def test_frontal_reaction_and_over_shoulder_options(self):
        for action in ("语音", "横拍"):
            seen = {s["action_plan"]["visible"] for s in self.scenes
                    if s["action"] == action and s["hold"] != "离手"}
            self.assertEqual(seen, {"front", "back"}, action)
        self.assertTrue(any(s["action"] == "语音" and s["hold"] == "离手"
                            and "托槽" in s["action_plan"]["support"] for s in self.scenes))

    def test_variety_and_preference(self):
        seen = set()
        preferred = 0
        for seed in range(256):
            group = pick_scenes.choose(self.scenes, 3, seed)
            variety = pick_scenes.variety(group)
            self.assertEqual(variety[:3], (3, 3, 3))
            self.assertGreaterEqual(variety[3], 2, "三张不应同一种握法")
            self.assertGreaterEqual(variety[4], 2, "三张不应都只看同一面")
            seen.update(s["id"] for s in group)
            preferred += sum(s["action"] in pick_scenes.PREFERRED for s in group)
        self.assertGreater(preferred, 256 * 2)
        self.assertEqual(seen, {s["id"] for s in self.scenes})

    def test_limited_catalog_keeps_the_requested_count(self):
        pool = [s for s in self.scenes if s["hold"] == "单手"
                and s["action_plan"]["visible"] == "front"]
        result = pick_scenes.choose(pool, 3, seed=5)
        self.assertEqual(len({s["id"] for s in result}), 3)
        self.assertEqual(pick_scenes.variety(result)[3:], (1, 1))

    def test_skip_and_limits(self):
        skip = ["rooftop", "lantern"]
        count = len(self.scenes) - len(skip)
        picked = pick_scenes.choose(self.scenes, count, 0, skip)
        self.assertEqual({s["id"] for s in picked}, {s["id"] for s in self.scenes} - set(skip))
        for invalid in (-1, 0, count + 1):
            with self.assertRaises(ValueError):
                pick_scenes.choose(self.scenes, invalid, 0, skip)
        with self.assertRaises(ValueError):
            pick_scenes.choose(self.scenes, 1, skip=["unknown-id"])
        with self.assertRaises(ValueError):
            pick_scenes.choose(self.scenes * 2, 1)

    def test_reproduce_from_other_directory(self):
        args = [sys.executable, "-B", pick_scenes.__file__, "--count", "4",
                "--seed", "7", "--skip", "rooftop", "lantern"]
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.check_output(args, cwd=directory)
        expected = pick_scenes.choose(self.scenes, 4, 7, ["rooftop", "lantern"])
        self.assertEqual(json.loads(result), expected)


if __name__ == "__main__":
    unittest.main()
