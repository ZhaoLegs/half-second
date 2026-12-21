"""只在临时批次中测试可选的场景复核，照片以摘要测试字节代替。"""

from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "quality.py"
spec = spec_from_file_location("quality", SCRIPT)
quality = module_from_spec(spec)
spec.loader.exec_module(quality)

EVIDENCE = {
    "use": "看取景屏，后摄朝前方的船。",
    "support": "屈肘，双手分握两端。",
    "face_light": "眼下受光。",
}
IMPACT = "蓝天留白把迎光的侧脸和银色机身托了出来。"
TEXTURE = {"skin_response": "笑意抬起颧面，眼下留一线短影，嘴角稍暖。",
           "phone_finish": "银边反出天光，镜片有偏冷的小亮点，指尖下有接触影。"}


class SceneReviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        (self.folder / "A.png").write_bytes(b"current")
        self.save("镜头.json", [{"id": "A", "image": "A.png"}])
        self.save("批次.json", {"require_scene_review": True})

    def save(self, filename, data):
        (self.folder / filename).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def approved(self, image="A.png"):
        entry = quality.template(self.folder, image)
        entry.update(checks=dict.fromkeys(quality.CRITERIA, "通过"), skin="肤色自然。", note="双肘完整。")
        for field, (label, _) in quality.REVIEWS.items():
            entry[field] = {"status": "符合" if field == "intent" else "通过", "note": label}
        entry["scene_review"] = {k: {"status": "通过", "note": v} for k, v in EVIDENCE.items()}
        return entry

    def record(self, **phases):
        self.save("验收.json", {"version": 2, "rows": {"A": phases}})

    def check(self, code, *args):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), str(self.folder), "--check", *args],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_init_adds_pending_reviews_to_each_registered_version_only_when_enabled(self):
        (self.folder / "A0.png").write_bytes(b"first")
        for meta, fields in (
            ({}, set()),
            ({"require_scene_review": False}, set()),
            ({"require_scene_review": True}, {*EVIDENCE, "ad_impact"}),
            ({"require_scene_review": True, "require_ad_impact": False}, set(EVIDENCE)),
            ({"require_ad_impact": True}, {"ad_impact"}),
            ({"require_texture_review": True}, set(TEXTURE)),
            ({"require_scene_review": True, "require_texture_review": True}, {*EVIDENCE, "ad_impact", *TEXTURE}),
        ):
            self.save("批次.json", meta)
            self.check(1, "--init", "--original", "A=A0.png")
            manifest = self.folder / "验收.json"
            versions = quality.read(manifest)["rows"]["A"]
            self.assertEqual(set(versions), {"first", "current"})
            for entry in versions.values():
                if fields:
                    self.assertEqual(entry["scene_review"], {k: {"status": "待核", "note": ""} for k in fields})
                else:
                    self.assertNotIn("scene_review", entry)
            manifest.unlink()

    def test_default_impact_requirement_survives_deleted_field_but_can_be_disabled(self):
        self.check(1, "--init")
        data = quality.read(self.folder / "验收.json")
        self.assertIs(data["require_ad_impact"], True)
        data["rows"]["A"]["current"] = self.approved()  # 其余三项全通过，漏填第四项
        self.save("验收.json", data)
        self.assertIn("广告视觉冲击力待核", self.check(1))
        self.save("批次.json", {"require_scene_review": True, "require_ad_impact": False})
        self.assertNotIn("广告视觉冲击力", self.check(0))

    def test_legacy_scene_review_and_explicit_impact_gate(self):
        entry = self.approved()
        self.record(current=entry)
        before = (self.folder / "验收.json").read_bytes()
        self.assertNotIn("广告视觉冲击力", self.check(0))
        self.save("批次.json", {"require_scene_review": True, "require_ad_impact": True})
        self.assertIn("广告视觉冲击力待核", self.check(1))
        self.assertEqual(before, (self.folder / "验收.json").read_bytes())
        scene = entry["scene_review"]
        scene["ad_impact"] = {"status": "待核", "note": ""}
        self.record(current=entry)
        self.assertIn("广告视觉冲击力待核", self.check(1))
        scene["ad_impact"] = {"status": "需修", "note": "人物和背景重叠。"}
        self.record(current=entry)
        self.assertIn("返修词", self.check(2))
        entry["fix"] = "退一步，让人物轮廓落在天光里。"
        self.record(current=entry)
        self.assertIn("广告视觉冲击力需修 人物和背景重叠。", self.check(1))
        scene["ad_impact"] = {"status": "通过", "note": IMPACT}
        self.record(current=entry)
        self.assertIn("广告视觉冲击力通过 " + IMPACT, self.check(0))
        del scene["support"]
        self.record(current=entry)
        self.assertIn("身体支点待核", self.check(1))

    def test_impact_only_still_requires_its_own_status_and_note(self):
        self.save("批次.json", {"require_ad_impact": True})
        entry = self.approved()
        del entry["scene_review"]
        self.record(current=entry)
        self.assertIn("广告视觉冲击力待核", self.check(1))
        for review in ({"note": IMPACT}, {"status": "不适用", "note": IMPACT},
                       {"status": "通过"}, {"status": "通过", "note": " "},
                       {"status": "需修", "note": 123}):
            with self.subTest(review=review):
                entry["scene_review"] = {"ad_impact": review}
                self.record(current=entry)
                self.assertIn("scene_review.ad_impact", self.check(2))
        entry["scene_review"] = {"ad_impact": {"status": "通过", "note": IMPACT}}
        self.record(current=entry)
        self.assertNotIn("手机用途", self.check(0))

    def test_review_flags_must_be_boolean(self):
        for flag in ("require_ad_impact", "require_texture_review"):
            for invalid in ("true", None, 1):
                self.save("批次.json", {flag: invalid})
                self.assertIn(flag, self.check(2, "--init"))
                self.assertFalse((self.folder / "验收.json").exists())
            self.save("批次.json", {})
            self.save("验收.json", {"version": 2, flag: "false", "rows": {}})
            self.assertIn(flag, self.check(2))
            (self.folder / "验收.json").unlink()

    def test_texture_reviews_are_independent_of_ad_impact_and_old_skin_notes(self):
        entry = self.approved()
        scene = entry["scene_review"]
        scene["ad_impact"] = {"status": "通过", "note": IMPACT}
        self.record(current=entry)
        self.assertNotIn("人物质感待核", self.check(0))
        before = (self.folder / "验收.json").read_bytes()
        self.save("批次.json", {"require_scene_review": True, "require_texture_review": True})
        output = self.check(1)
        self.assertIn("人物质感待核", output)
        self.assertIn("机身质感待核", output)
        self.assertEqual(before, (self.folder / "验收.json").read_bytes())
        scene["skin_response"] = {"status": "通过", "note": TEXTURE["skin_response"]}
        self.record(current=entry)
        self.assertIn("机身质感待核", self.check(1))
        scene["phone_finish"] = {"status": "通过", "note": TEXTURE["phone_finish"]}
        self.record(current=entry)
        output = self.check(0)
        for evidence in TEXTURE.values():
            self.assertIn(evidence, output)
        del scene["ad_impact"]
        self.save("批次.json", {"require_texture_review": True, "require_ad_impact": True})
        self.record(current=entry)
        self.assertIn("广告视觉冲击力待核", self.check(1))

    def test_texture_review_provenance_and_failure(self):
        self.save("批次.json", {"require_texture_review": True})
        self.check(1, "--init")
        data = quality.read(self.folder / "验收.json")
        self.assertTrue(data["require_texture_review"])
        self.save("批次.json", {})
        entry = self.approved()
        data["rows"]["A"]["current"] = entry
        scene = entry["scene_review"]
        scene["skin_response"] = {"status": "不适用", "note": "只见背影。"}
        scene["phone_finish"] = {"status": "需修", "note": "镜片黑成一片。"}
        self.save("验收.json", data)
        self.assertIn("返修词", self.check(2))
        entry["fix"] = "保留握姿，给镜片补回侧窗反光。"
        self.save("验收.json", data)
        self.assertIn("机身质感需修", self.check(1))
        scene["phone_finish"] = {"status": "通过", "note": TEXTURE["phone_finish"]}
        self.save("验收.json", data)
        self.assertIn("人物质感不适用 只见背影。", self.check(0))
        for field in TEXTURE:
            scene[field]["note"] = " "
            self.save("验收.json", data)
            self.assertIn("scene_review." + field + ".note", self.check(2))
            scene[field] = {"status": "通过", "note": TEXTURE[field]}

    def test_old_record_is_unchanged_and_only_pending_after_opt_in(self):
        entry = self.approved()
        del entry["scene_review"]
        self.record(first=entry)
        manifest = self.folder / "验收.json"
        before = manifest.read_bytes()
        self.assertIn("手机用途待核", self.check(1))
        self.save("批次.json", {})
        self.assertNotIn("手机用途", self.check(0))
        self.assertEqual(before, manifest.read_bytes())
        self.save("批次.json", {"require_scene_review": "true"})
        self.assertIn("require_scene_review", self.check(2))

    def test_all_three_need_a_pass_and_their_own_evidence(self):
        self.record(current=self.approved())
        output = self.check(0)
        for field, note in EVIDENCE.items():
            self.assertIn(note, output)
            entry = self.approved()
            scene = entry["scene_review"]
            del scene[field]
            self.record(current=entry)
            self.assertIn("当前通过 0/1", self.check(1))
            for value in ({"status": "通过", "note": " "}, {"status": "通过"},
                          {"status": "不适用", "note": note}, {"status": "通过", "note": 42}):
                with self.subTest(field=field, value=value):
                    scene[field] = value
                    self.record(current=entry)
                    with self.assertRaisesRegex(ValueError, "scene_review." + field):
                        quality.assess(self.folder)

    def test_scene_repair_needs_a_fix_and_overrides_pending_even_when_hardware_passes(self):
        self.save("批次.json", {"require_scene_review": True, "require_hardware": True})
        entry = self.approved()
        entry["scene_review"]["use"] = {"status": "需修", "note": "船在身后。"}
        entry["scene_review"]["support"] = {"status": "待核", "note": ""}
        self.record(current=entry)
        self.assertIn("返修词", self.check(2))
        entry["fix"] = "移到侧后方，让后摄对准船。"
        self.record(current=entry)
        with patch.object(quality, "check_hardware") as verify:
            rows, stats = quality.assess(self.folder)
            verify.assert_called_once()
        self.assertEqual(rows["A"]["current"]["status"], "需修")
        self.assertEqual(stats["current"]["failed"], 1)
        self.save("批次.json", {"require_scene_review": True})
        self.assertIn("手机用途需修 船在身后。", self.check(1))

    def test_first_and_current_are_separate_and_changed_files_need_review(self):
        (self.folder / "A0.png").write_bytes(b"first")
        first = self.approved("A0.png")
        first["scene_review"]["face_light"] = {"status": "需修", "note": "只亮发梢。"}
        first["fix"] = "转头接侧光。"
        self.record(first=first, current=self.approved())
        output = self.check(0)
        self.assertIn("面部受光需修", output)
        self.assertIn("当前通过 1/1", output)
        (self.folder / "A.png").write_bytes(b"changed")
        self.assertIn("图片内容已变", self.check(1))


if __name__ == "__main__":
    unittest.main()
