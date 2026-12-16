"""握姿的独立几何检查，无需 Blender、照片或网络。"""
import importlib.util
import math
from pathlib import Path
import unittest


path = Path(__file__).resolve().parents[1] / "grip_rig.py"
spec = importlib.util.spec_from_file_location("grip_rig", path)
rig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rig)


def gap(point):
    """到裸机圆角矩形柱的外部距离，正面玻璃及倒角取包络面。"""
    x, y, z = map(abs, point)
    corner = math.hypot(max(x-22.95, 0), max(y-62, 0))
    return math.hypot(max(corner-13, 0), max(z-4.375, 0))


class GripTest(unittest.TestCase):
    def test_topology(self):
        self.assertEqual(set(rig.POSES), {"read", "landscape", "call", "voice", "shutter", "share"})
        for pose in rig.POSES:
            hands = rig.grip_data(pose)
            expected = {"left", "right"} if pose == "landscape" else (
                {"left"} if pose in ("call", "share") else {"right"})
            self.assertEqual(len(hands), len(expected))
            self.assertEqual({hand["side"] for hand in hands}, expected)
            for hand in hands:
                fingers = hand["fingers"]
                self.assertEqual(set(fingers), {"thumb", "index", "middle", "ring", "little"})
                for name, chain in fingers.items():
                    with self.subTest(pose=pose, hand=hand["side"], digit=name):
                        self.assertEqual(len(chain), 4)
                        self.assertTrue(all(len(p) == 3 and all(map(math.isfinite, p)) for p in chain))
                        for a, b in zip(chain, chain[1:]):
                            self.assertLessEqual(11, math.dist(a, b))
                            self.assertLessEqual(math.dist(a, b), 40)

    def test_contacts_and_clearance(self):
        for pose in rig.POSES:
            for hand in rig.grip_data(pose):
                self.assertGreater(gap(hand["wrist"]), 9)
                for name, chain in hand["fingers"].items():
                    with self.subTest(pose=pose, hand=hand["side"], digit=name):
                        self.assertAlmostEqual(gap(chain[-1]), 7.5 if name == "thumb" else 6.5)
                        for point, radius in zip(chain, (6, 5, 4.5)):
                            self.assertGreaterEqual(gap(point), radius)
                        for a, b in zip((hand["wrist"],) + chain, chain):
                            for i in range(41):
                                point = tuple(x + (y-x)*i/40 for x, y in zip(a, b))
                                self.assertGreaterEqual(gap(point), 3.6)
                                x, y, z = point
                                if z > 0:
                                    self.assertFalse(abs(x) < 36.5 and 26.7 < y < 75.4,
                                                     "持机手不应横过机背镜头区")

    def test_pose_intent(self):
        shutter = rig.grip_data("shutter")[0]["fingers"]
        self.assertEqual(shutter["thumb"][-1], (0, -50, -11.875))
        self.assertEqual(shutter["little"][-1][1], -81.5)
        voice = rig.grip_data("voice")[0]["fingers"]
        for finger in ("index", "middle", "ring", "little"):
            self.assertEqual(voice[finger][-1][2], 10.875)
        call = rig.grip_data("call")[0]["fingers"]
        self.assertTrue(all(p[2] >= 0 for chain in call.values() for p in chain))
        left, right = rig.grip_data("landscape")
        self.assertGreater(left["wrist"][1], 75)
        self.assertLess(right["wrist"][1], -75)
        self.assertLess(right["fingers"]["thumb"][-1][2], -4.375)

    def test_view_and_bounds(self):
        for pose in rig.POSES:
            hint = rig.camera_hint(pose)
            direction, up = hint["direction"], hint["up"]
            self.assertGreater(math.hypot(*direction), 0)
            self.assertLess(abs(sum(a*b for a, b in zip(direction, up))), .2)
            for hand in rig.grip_data(pose):
                points = [hand["wrist"]] + [p for f in hand["fingers"].values() for p in f]
                for point in points:
                    self.assertLess(math.dist(point, hint["target"]) + 9, hint["span"]/2)
        self.assertEqual(rig.camera_hint("landscape")["up"], (-1, 0, 0))

    def test_fresh_data_and_bad_input(self):
        rig.grip_data("shutter")[0]["fingers"].clear()
        self.assertEqual(len(rig.grip_data("shutter")[0]["fingers"]), 5)
        with self.assertRaises(ValueError):
            rig.build_grip("unknown")


if __name__ == "__main__":
    unittest.main()
