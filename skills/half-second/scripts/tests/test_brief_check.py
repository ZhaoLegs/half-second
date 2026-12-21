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

    def test_portrait_run_checks_expression_and_light_without_changing_inputs(self):
        cases = [
            {"id": "S1", "render": "窗前二十岁东亚女生笑起来，眼尾平展，白纱透光，鼻翼下有短影。"},
            {"id": "S2", "prompt": "飘窗前二十岁东亚男生嘴角上扬，极浅笑纹，浅灰窗垫，毛尖发亮。"},
            {"id": "S3", "prompt": "白色工作室窗台拍花，嘴角微翘，几乎没有眼角纹。"},
            {"id": "S4", "prompt": "白纱窗前，笑时眼尾轻收，脸颊托起下眼睑，耳前转暗。"},
            {"id": "S5", "prompt": "窗边二十岁东亚白衣女生专注，眼尾平缓，鼻侧有浅影。"},
        ]
        ref = {"mode": "text", "source": "侧窗", "detail": "窄光在耳前转暗"}
        rows = self.report(*(dict(c, skin_reference=ref) for c in cases), flags=("--portrait",))
        self.assertEqual([r.split()[0] for r in rows.splitlines()[1:]], ["S1", "S2", "S2", "S3", "S3"])
        self.assertIn("静态纹", rows)
        self.assertIn("明暗交界", rows)

    def test_portrait_reference_record_distinguishes_identity_from_skin(self):
        base = {"id": "N", "prompt": "同人续拍一位女生，鼻侧留短影。",
                "capture": "fresh", "base": "底片/N.png", "render_references": ["face.png"],
                "reference_roles": {"face.png": "人物长相"}}
        ref = {"mode": "local", "source": "light.png", "detail": "眼下短影"}
        def notes(**kwargs):
            return self.report(dict(base, **kwargs), flags=("--portrait",)).splitlines()[1:]
        self.assertTrue(notes())
        self.assertFalse(notes(skin_reference=ref))
        self.assertFalse(notes(skin_reference=dict(ref, mode="text", source="文字基准")))
        attached = dict(ref, mode="attached")
        self.assertTrue(notes(skin_reference=attached))
        self.assertTrue(notes(skin_reference=dict(attached, source="face.png"),
                              reference_roles={"face.png": "只借人物长相"}))
        self.assertTrue(notes(skin_reference=attached, render_references=["light.png"]))
        self.assertFalse(notes(skin_reference=attached, render_references=["light.png"],
                               reference_roles={"light.png": "肤质"}))
        self.assertFalse(notes(capture="edit"))
        self.assertFalse(notes(prompt="白色窗台，只拍女生的手。"))
        self.assertFalse(notes(prompt="请只改手机，不动其他。"))

    def test_texture_attachment_plan_then_actual(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            asset = folder / "reference.png"
            source = folder / "镜头.json"
            rec = folder / "生成记录.json"
            ref = {"mode": "planned", "source": asset.name, "detail": "眼下短影与颧面的亮暗过渡"}
            row = {"id": "W", "capture": "fresh", "prompt": "22岁东亚男生正在说话。",
                   "skin_reference": ref, "planned_references": [asset.name]}

            def notes():
                data = json.dumps([row], ensure_ascii=False)
                source.write_text(data, encoding="utf-8")
                out = subprocess.run([sys.executable, "-B", str(SCRIPT), tmp, "--texture"],
                                     capture_output=True, text=True, check=True)
                self.assertEqual(source.read_text(encoding="utf-8"), data)
                return out.stdout.splitlines()[1:]

            self.assertTrue(notes())  # 计划中有原片但文件不存在
            asset.write_bytes(b"test")
            self.assertFalse(notes())
            row["render_references"] = []
            self.assertTrue(notes())
            ref["mode"] = "attached"
            self.assertTrue(notes())
            row.update(render_references=[asset.name], reference_roles={asset.name: "人物身份"})
            self.assertTrue(notes())
            row["reference_roles"][asset.name] = "只借肤质，不借人物身份"
            self.assertTrue(notes())  # 缺独立记录
            row["render"] = row["prompt"]
            rec.write_text(json.dumps({"shots": [{"id": "W"}]}))
            self.assertTrue(notes())
            rec.write_text(json.dumps({"shots": [{"id": "W", "attachment_count": 0}]}))
            self.assertTrue(notes())
            recorded = {"id": "W", "actual_prompt": row["render"], "attachment_count": 1,
                        "render_references": ["other.png"]}
            rec.write_text(json.dumps({"shots": [recorded]}))
            self.assertTrue(notes())
            recorded.update(render_references=[asset.name], reference_roles={asset.name: "只认长相"})
            rec.write_text(json.dumps({"shots": [recorded]}))
            self.assertTrue(notes())
            recorded.update(reference_roles=row["reference_roles"])
            rec.write_text(json.dumps({"shots": [recorded]}))
            self.assertFalse(notes())
            row.pop("render")
            self.assertTrue(notes())

    def test_texture_call_requires_actual_prompt_and_all_roles_even_for_identity(self):
        prompt = "同人续拍，22岁东亚女生说话。"
        local = {"mode": "text", "source": "文字", "detail": "眼下短影", "reason": "无相容肤质图"}
        inputs, records, invalid = [], [], []

        def add(paths, roles=None, *, bad=False, changes=None, ref=local):
            key = str(len(inputs) + 1)
            shot = {"id": key, "capture": "fresh", "render": prompt, "render_references": paths,
                    "skin_reference": ref}
            record = {"id": key, "actual_prompt": prompt, "attachment_count": len(paths),
                      "render_references": paths}
            if roles is not None:
                shot["reference_roles"] = record["reference_roles"] = roles
            inputs.append(shot)
            record.update(changes or {})
            records.append(record)
            if bad:
                invalid.append(key)
            return record

        add([])  # 纯文字回退，不要求虚构附件用途
        del add([], bad=True)["actual_prompt"]
        del add([], bad=True)["render_references"]
        add([], bad=True, changes={"actual_prompt": "另一稿"})
        add([], bad=True, changes={"reference_roles": {"extra.png": "身份"}})
        identity = {"id.png": "只借人物身份"}
        add(["id.png"], identity)
        del add(["id.png"], identity, bad=True)["reference_roles"]
        add(["id.png"], identity, bad=True, changes={"reference_roles": {"id.png": "皮肤质感"}})
        add(["id.png"], {"id.png": " "}, bad=True)
        add(["id.png"], identity, bad=True, changes={"attachment_count": True})
        skin = {"mode": "attached", "source": "light.png", "detail": "眼下短影"}
        paths, roles = ["light.png", "id.png"], {"light.png": "肤质", **identity}
        add(paths, roles, ref=skin)
        add(paths, roles, ref=skin, bad=True, changes={"render_references": paths[::-1]})
        add(paths, roles, ref=skin, bad=True, changes={"reference_roles": {"light.png": "肤质"}})
        add(paths, roles, ref=skin, bad=True, changes={"reference_roles": {**roles, "id.png": "构图"}})
        add(paths, {**roles, "extra.png": "构图"}, ref=skin, bad=True)

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "镜头.json").write_text(json.dumps(inputs), encoding="utf-8")
            (folder / "生成记录.json").write_text(json.dumps({"shots": records}), encoding="utf-8")
            result = subprocess.run([sys.executable, "-B", str(SCRIPT), tmp, "--texture"],
                                    capture_output=True, text=True, check=True)
            self.assertEqual({line.split()[0] for line in result.stdout.splitlines()[1:]}, set(invalid))

    def test_texture_fallback_and_nonportrait_scope(self):
        ref = {"mode": "local", "source": "图号", "detail": "脸侧的色差"}
        shot = {"prompt": "年轻东亚女生望向窗外。", "skin_reference": ref}
        fallback = dict(shot, skin_reference=dict(ref, reason="本工具只接受文字"))
        out = self.report(shot, fallback, dict(shot, capture="edit"),
                          dict(shot, prompt="只拍背影"), dict(shot, prompt="只拍手部特写"),
                          dict(fallback, render_references=["a.png"],
                               reference_roles={"a.png": "参考肤质"}),
                          flags=("--texture",))
        self.assertEqual({r.split()[0] for r in out.splitlines()[1:]}, {"1", "6"})
        self.assertIn("local/text", out)
        self.assertIn("render_references", self.report(dict(fallback, image="result.png"), flags=("--texture",)))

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
