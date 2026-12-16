"""Exercise the command line exporters with temporary inputs only."""

from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


SCRIPTS = Path(__file__).resolve().parents[1]


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.targets = set()
        self.images = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if "id" in values:
            self.ids.add("#" + values["id"])
        if "href" in values:
            self.targets.add(values["href"])
        if "src" in values:
            self.images.append(values["src"])


class RenderTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.new = self.root / "拍摄"
        self.new.mkdir()
        self.shot = dict(id="A", brief="休息时", ratio="3:4", title="窗边看手机", prompt="一手握住手机。")

    def save(self, path, data):
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def run_tool(self, script, *args, check=True):
        return subprocess.run([sys.executable, "-B", str(SCRIPTS / script), *args],
                              cwd=self.new, capture_output=True, text=True, check=check)

    def page(self, filename, count):
        text = (self.new / filename).read_text(encoding="utf-8")
        parser = Links()
        parser.feed(text)
        self.assertFalse(parser.targets - parser.ids)
        self.assertEqual(len(parser.images), count)
        for url in parser.images:
            self.assertTrue(url.startswith("data:image/"))
        self.assertNotIn(str(self.root), text)
        self.assertIn("default-src 'none'", text)
        return text

    def test_text_only_and_escaping(self):
        shot = dict(self.shot, prompt="<script>example()</script>")
        self.save(self.new / "镜头.json", [shot])
        self.run_tool("render_sheet.py", "镜头.json", "镜头.html")
        text = self.page("镜头.html", 0)
        self.assertIn("&lt;script&gt;example()&lt;/script&gt;", text)
        self.assertEqual(text.count('class="swatch-card"'), 4)
        self.assertIn("一部无标识的浅银色直板手机", text)
        for label in ("手部造型", "手机与人", "语音对话", "视频与拍摄", "语音远距唤醒", "屏幕内容", "手臂与手", "干爽",
                      "生图模型", "人物状态", "读屏姿态", "同组选角"):
            self.assertIn("· " + label + "。", text)

    def test_prompt_delivery_and_edit_history(self):
        item = dict(self.shot, base="original.png", render="只移走背景杂物。",
                    prompt="中景，从使用者左肩后拍。")
        self.save(self.new / "镜头.json", [item])
        self.run_tool("render_sheet.py", "镜头.json", "镜头.html")
        text = self.page("镜头.html", 0)
        for signal in ("实际编辑指令 · 需原图", "复制独立重拍词", item["render"], item["prompt"],
                       "出图后按编号逐张附上完整中文提示词", "· 场景减法。",
                       "GPT Image 2.6", "不同场景默认用不同模特"):
            self.assertIn(signal, text)

    def test_review_and_comparison(self):
        # The exporters embed bytes, no image decoder or published samples needed.
        self.shot["image"] = "shot.png"
        previous = self.root / "之前"
        previous.mkdir()
        for folder in (previous, self.new):
            (folder / "shot.png").write_bytes(b"sample")
            self.save(folder / "镜头.json", [self.shot])
        meta = dict(title="评片", heading="取景", intro="观察持机手")
        ref = dict(file="shot.png", label="参照", note="腕部放松")
        row = dict(id="A", topic="握姿", headline="放松手腕", refs=[ref], seen="腕部略紧",
                   cause="手臂悬空", check="肘部有支撑", edit="手臂靠住桌沿", prompt="前臂搭在桌边")
        for study in (False, True):
            self.save(self.new / "评片.json", dict(meta, mode="review", study=study, rows=[row],
                                               wardrobe=[ref] if study else []))
            self.run_tool("render_comparison.py", "评片.json")
            self.assertIn(row["edit"], self.page("评片与优化.html", 3 if study else 2))
        self.run_tool("render_sheet.py", "镜头.json", "镜头.html")
        self.assertIn(row["edit"], self.page("镜头.html", 1))
        row.update(previous="之前", ref="shot.png", label="姿态", sourceNote="参考", oldNote="偏紧",
                   newNote="放松", version="初版")
        self.save(self.new / "对照.json", dict(meta, rows=[row]))
        self.run_tool("render_comparison.py", "对照.json")
        self.assertIn(row["newNote"], self.page("镜头对照.html", 3))

    def test_outside_image_rejected(self):
        (self.root / "private.png").write_bytes(b"sample")
        self.save(self.new / "镜头.json", [dict(self.shot, image="../private.png")])
        result = self.run_tool("render_sheet.py", "镜头.json", "镜头.html", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.new / "镜头.html").exists())


if __name__ == "__main__":
    unittest.main()
