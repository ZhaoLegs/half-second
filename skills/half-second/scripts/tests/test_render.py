"""Exercise the command line exporters with temporary inputs only."""

from html.parser import HTMLParser
import json
from pathlib import Path
import shutil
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
        self.assertIn("一部银色 18 Pro（项目统一的三维摄影近似模型）", text)
        self.assertNotIn("少安排举机拍照", text)
        for label in ("手部造型", "手机与人", "语音对话", "视频与拍摄", "语音远距唤醒", "屏幕内容", "手臂与手", "干爽",
                      "生图模型", "人物状态", "读屏姿态", "同组选角", "手臂比例"):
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

    def test_fresh_plate_is_not_an_edit(self):
        shot = dict(self.shot, capture="fresh", base="底片/N01.png", render="在琴房内拍摄。")
        self.save(self.new / "镜头.json", [shot])
        self.run_tool("render_sheet.py", "镜头.json", "镜头.html")
        text = self.page("镜头.html", 0)
        self.assertIn("实际生图用的完整提示词", text)
        self.assertIn(shot["render"], text)
        self.assertNotIn("实际编辑指令 · 需原图", text)
        self.assertNotIn("复制独立重拍词", text)

    @unittest.skipUnless(shutil.which("node"), "需要 Node 验证离线指令")
    def test_instruction_routes(self):
        # Exercise the actual prompt builder before the page binds its DOM events.
        js = (SCRIPTS / "render_sheet.js").read_text(encoding="utf-8").split("function update()")[0]
        master = (SCRIPTS.parent / "references/master-prompt.txt").read_text(encoding="utf-8")
        mock = """
            const fields = {master:{textContent: process.argv[1]}, count:{value:'3'}, device:{textContent:'银色 18 Pro'}};
            const document = {querySelectorAll:()=>[], getElementById:id=>fields[id]??={value:''}};
        """
        exercise = """
            route='random'; mode.value='photo';
            const fresh=instruction();
            inputs.random.value='随机三张，不要广告感，像朋友随手拍';
            const candid=instruction();
            route='written'; inputs.written.value='雨天公交站，平视自然抓拍';
            const documentary=instruction();
            route='written'; inputs.written.value='在琴房练习';
            const fieldsBySelector={'.pick.composition':{}, '.prompt':{textContent:'旧动作全文'},
                'h2':{textContent:'示例'}, '.row b':{textContent:'A'}, 'h3':{textContent:'局部'}};
            styleShot={dataset:{file:'sample.png'}, closest:()=>styleShot, querySelector:s=>fieldsBySelector[s]};
            const styled=instruction();
            delete fieldsBySelector['.pick.composition'];
            const colored=instruction();
            route='revise'; source.value='own'; mode.value='edit';
            local={dataset:{file:'original.png'}};
            const edit=text=>{inputs.revise.value=text; return instruction()};
            console.log(JSON.stringify([fresh, styled, colored, edit('胳膊比例不对'), edit('前臂太长'),
                edit('保留前臂比例，改成竖靠谱架语音对话'), edit('人物质感还是欠缺一些'),
                edit('不要那么多的痘印'), edit('保留人物质感，只去汗'), edit('手机质感不够'),
                ['增加这种广告感或者这种大片感呀','原片不够大片','缺少广告大片的视觉冲击力','缺了商拍感'].map(edit),
                ['保留广告感，只去汗','不要大片感','不要商拍感','把广告牌拿掉','一大片树叶挡住了脸','广告感太强','只改左手拇指'].map(edit),
                candid, documentary]));
        """
        result = subprocess.run(["node", "-e", mock + js + exercise, master],
                                text=True, capture_output=True, check=True)
        fresh, styled, colored, arm, forearm, stand, portrait, skin, sweat, device, ad_edits, other_edits, candid, documentary = json.loads(result.stdout)
        for change in ad_edits:
            self.assertEqual(change.count('· 广告取景。'), 1)
            self.assertNotIn('· 人物质感。', change)
        self.assertIn("朋友随手拍", candid)
        self.assertIn("平视自然抓拍", documentary)
        self.assertIn("只改左手拇指", other_edits[-1])
        self.assertIn("请基于对应原图返修", other_edits[-1])
        for change in [*other_edits, candid, documentary]:
            self.assertNotIn('· 广告取景。', change)
        for prompt in (fresh, styled, colored):
            self.assertEqual(prompt.count('· 广告取景。'), 1)
            self.assertIn("从零生成", prompt)
            self.assertIn("不把旧作、样片或同组前一张作为编辑底图", prompt)
            self.assertNotIn("请基于对应原图返修", prompt)
            self.assertNotIn("旧动作全文", prompt)
        self.assertIn("只借构图关系", styled)
        self.assertIn("只借光色，不沿用旧动作", colored)
        for edit in (arm, forearm):
            self.assertIn("original.png", edit)
            self.assertIn("请基于对应原图返修", edit)
            self.assertIn("· 手臂比例。", edit)
            self.assertNotIn("从零生成", edit)
        self.assertNotIn("· 手臂比例。", stand)
        self.assertIn("· 语音远距唤醒。", stand)
        self.assertIn("竖放时", stand)
        self.assertNotIn("· 语音对话。", stand)
        self.assertIn("· 人物质感。", portrait)
        self.assertIn("· 人物状态。", portrait)
        self.assertIn("· 人物质感。", skin)
        self.assertNotIn("· 人物状态。", skin)
        self.assertIn("· 干爽。", sweat)
        self.assertIn("· 机身质感。", device)
        for targeted in (portrait, skin, sweat):
            self.assertNotIn("· 机身质感。", targeted)
        for targeted in (sweat, device):
            self.assertNotIn("· 人物质感。", targeted)
            self.assertNotIn("· 人物状态。", targeted)

    def test_current_scene_review_is_escaped_and_tied_to_image(self):
        image = self.new / "shot.png"
        image.write_bytes(b"sample")
        self.save(self.new / "镜头.json", [dict(self.shot, image=image.name)])
        self.save(self.new / "批次.json", {"require_scene_review": True, "require_texture_review": True})
        self.run_tool("quality.py", ".", "--init", "--first")
        path = self.new / "验收.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        scene = data["rows"]["A"]["first"]["scene_review"]
        scene["ad_impact"] = {"status": "通过", "note": "轮廓落在<蓝天>里。"}
        scene["skin_response"] = {"status": "通过", "note": "眼下短影衬出<颧面>起伏。"}
        self.save(path, data)
        self.run_tool("render_sheet.py", "镜头.json", "镜头.html")
        text = self.page("镜头.html", 1)
        self.assertIn("广告视觉冲击力通过 轮廓落在&lt;蓝天&gt;里。", text)
        self.assertIn("人物质感通过 眼下短影衬出&lt;颧面&gt;起伏。", text)
        self.assertIn("机身质感待核", text)
        self.assertIn("面部受光待核", text)
        del scene["ad_impact"]
        self.save(path, data)
        self.run_tool("render_sheet.py", "镜头.json", "镜头.html")
        self.assertIn("广告视觉冲击力待核", self.page("镜头.html", 1))
        image.write_bytes(b"replacement")
        self.run_tool("render_sheet.py", "镜头.json", "镜头.html")
        self.assertNotIn('class="scene-result"', self.page("镜头.html", 1))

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
