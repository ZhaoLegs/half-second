import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "brief_check.py"


class BriefCheckTest(unittest.TestCase):
    def report(self, *shots, flags=("--young-asian", "--light-materials")):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "镜头.json"
            data = json.dumps(shots, ensure_ascii=False)
            source.write_text(data, encoding="utf-8")
            result = subprocess.run([sys.executable, "-B", str(SCRIPT), folder, *flags],
                                    capture_output=True, text=True, check=True)
            self.assertEqual(source.read_text(encoding="utf-8"), data)
            return result.stdout

    def test_default_only_checks_missing_text(self):
        report = self.report({"prompt": "女生坐在深木墙前"}, {"render": 2}, flags=())
        self.assertEqual(report.splitlines()[1:], ["2 缺少摄影词"])

    def test_render_first_and_blank_fallback(self):
        report = self.report(
            {"id": "A1", "render": "二十三岁东亚女生，浅木桌", "prompt": "女生，胡桃木"},
            {"id": "A2", "render": "  ", "prompt": "年轻亚洲人，深木墙与棕黄滤镜"},
            {"id": "A3", "prompt": "胡桃木桌、深棕木色和深木色背景"})
        self.assertNotIn("A1", report)
        self.assertNotIn("选角", report)
        for word in ("深木墙", "棕黄滤镜", "胡桃木", "深棕木色", "深木色"):
            self.assertIn(word, report)

    def test_casting_requires_explicit_words(self):
        report = self.report(
            {"id": "A1", "prompt": "22岁女生，深棕肤色"},
            {"id": "A2", "prompt": "22岁女生，浅橄榄肤色"},
            {"id": "A3", "prompt": "22岁南亚男生，深棕肤色"},
            {"id": "A4", "prompt": "亚洲女性"})
        for key in ("A1", "A2", "A4"):
            self.assertIn(key + " 选角", report)
        self.assertNotIn("A3", report)
        self.assertNotIn("光色", report)

    def test_new_plate_is_still_checked_after_phone_render(self):
        shot = {"base": "底片/B1.png", "prompt": "女生坐在胡桃木桌边"}
        out = self.report(dict(shot, id="B1", capture="fresh"), dict(shot, id="B2"))
        self.assertIn("B1 选角", out)
        self.assertIn("B1 复核", out)
        self.assertNotIn("B2", out)

    def test_negatives_edits_and_no_cast(self):
        report = self.report(
            {"prompt": "年轻东亚女生，避开胡桃木、深木墙和棕黄滤镜，不用深棕木色"},
            {"prompt": "只拍女生的手，浅木桌"},
            {"prompt": "空景，无人物"},
            {"prompt": "保留原片的女生和胡桃木桌"},
            {"prompt": "女生坐在深木墙前", "base": "原片.png"})
        self.assertIn("仅供人工复核", report)
        self.assertEqual(len(report.splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
