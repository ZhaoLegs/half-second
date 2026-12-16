"""独立运行 python3 -B -m unittest discover -s scripts/tests。"""

from pathlib import Path
import subprocess
import sys
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scale_check.py"
RECT = (100, 80, 243.8, 80, 243.8, 380, 100, 380)


class ScaleCheckTest(unittest.TestCase):
    def cli(self, *args, expected=0):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), *map(str, args)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, expected, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout

    def test_no_physical_size_without_reference(self):
        report = self.cli("--corners", *RECT)
        self.assertIn("143.80  300.00  143.80  300.00", report)
        self.assertIn("相对偏差 +0.00%", report)
        self.assertIn("透视", report)
        self.assertNotIn("mm", report)

    def test_scale_requires_explicit_reference(self):
        for px, length, width in [(100, "150.0", "71.9"), (50, "300.0", "143.8")]:
            report = self.cli("--corners", *RECT, "--reference", px, 50)
            self.assertIn(f"长 {length} mm  宽 {width} mm", report)

    def test_rotation_and_reverse_traversal(self):
        # 以 (0.8, 0.6) 为单位方向旋转，长短边仍为 300 和 143.8。
        points = [(200, 100), (315.04, 186.28), (135.04, 426.28), (20, 340)]
        for loop in [points, points[1:] + points[:1], points[::-1]]:
            report = self.cli("--corners", *(n for p in loop for n in p))
            self.assertIn("300.00 × 143.80 px", report)
            self.assertIn("消旋后长宽比  2.0862", report)

    def test_signed_relative_error(self):
        report = self.cli("--corners", 0, 0, 100, 0, 100, 200, 0, 200)
        self.assertIn("-4.13%", report)

    def test_trapezoid_or_shear_suppresses_estimate(self):
        for shape in [(0, 0, 120, 0, 110, 250, 10, 250), (0, 0, 120, 0, 170, 250, 50, 250)]:
            report = self.cli("--corners", *shape, "--reference", 100, 50)
            self.assertIn("暂不估算", report)
            self.assertNotIn("mm", report)

    def test_segment_reports_only_projected_coverage(self):
        report = self.cli("--span", 10, 10, 40, 50, 100, 200)
        self.assertIn("50.00 px", report)
        self.assertIn("画宽 30.00%", report)
        self.assertIn("画高 20.00%", report)
        self.assertNotIn("mm", report)
        self.assertNotIn("长宽比", report)

    def test_near_phone_is_larger(self):
        report = self.cli("--face", 375, 200, 120, 1500, 1000)
        self.assertIn("1.875", report)
        self.assertIn("375.0 px", report)
        self.assertIn("250.0 px", self.cli("--face", 250, 200, 120, 1500, 1500))
        self.cli("--face", 250, 200, 120, 1500, 0, expected=2)

    def test_invalid_geometry_and_references(self):
        for bad in [RECT[:6], RECT[:6] + RECT[:2], (0, 0, 1, 1, 0, 1, 1, 0),
                    (0, 0, 2, 0, 1, 1, 2, 2), (0, 0, 1, 1, 2, 2, 0, 2),
                    ("nan", *RECT[1:]), ("inf", *RECT[1:]), (-1, *RECT[1:]),
                    (*RECT, "--reference", 1, 0), (*RECT, "--reference", 0, 1)]:
            with self.subTest(bad=bad):
                self.cli("--corners", *bad, expected=2)
        for bad in [(0, 0, 0, 0, 100, 200), (10, 10, 40, 50, 100, 20),
                    (0, 0, 1, 1, 2, 2, "--reference", 20, 10)]:
            self.cli("--span", *bad, expected=2)


if __name__ == "__main__":
    unittest.main()
