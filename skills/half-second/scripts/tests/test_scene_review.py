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
PROPORTION = "手和手机一起向前，近侧腕掌比远侧稍大，肘部仍在肩前自然弯折。"
TEXTURE = {"skin_response": "笑意抬起颧面，眼下留一线短影，嘴角稍暖。",
           "phone_finish": "银边反出天光，镜片有偏冷的小亮点，指尖下有接触影。"}
CAMPAIGN = {
    "first_read": "缩图先见横拍的人，船影没有盖过双手。",
    "interaction": "遮住手机后看不出双手在跟随船头取景。",
    "light_priority": "同一束侧光照亮近眼、指节和银边，眼睛最清晰。",
}


class SceneReviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "提示词" / "试拍"
        self.folder.mkdir(parents=True)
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

    def approved_campaign(self, image="A.png"):
        entry = self.approved(image)
        for field, note in {"ad_impact": IMPACT, **CAMPAIGN}.items():
            entry["scene_review"][field] = {"status": "通过", "note": note}
        return entry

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
            ({"require_proportion_review": True}, {"proportion"}),
            ({"require_texture_review": True}, set(TEXTURE)),
            ({"require_scene_review": True, "require_texture_review": True}, {*EVIDENCE, "ad_impact", *TEXTURE}),
            ({"require_campaign_review": False}, set()),
            ({"require_campaign_review": True}, {"ad_impact", *CAMPAIGN}),
            ({"require_scene_review": True, "require_texture_review": True, "require_campaign_review": True},
             {*EVIDENCE, "ad_impact", *TEXTURE, *CAMPAIGN}),
        ):
            self.save("批次.json", meta)
            self.check(1, "--init", "--original", "A=A0.png")
            manifest = self.folder / "验收.json"
            data = quality.read(manifest)
            self.assertIs(data.get("strict_campaign"), meta.get("require_campaign_review") or None)
            self.assertIs(data.get("require_proportion_review"), meta.get("require_proportion_review") or None)
            versions = data["rows"]["A"]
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
        for flag in ("require_ad_impact", "require_texture_review", "require_proportion_review",
                     "require_campaign_review", "strict_campaign"):
            for invalid in ("true", None, 1):
                self.save("批次.json", {flag: invalid})
                self.assertIn(flag, self.check(2, "--init"))
                self.assertFalse((self.folder / "验收.json").exists())
            self.save("批次.json", {})
            self.save("验收.json", {"version": 2, flag: "false", "rows": {}})
            self.assertIn(flag, self.check(2))
            (self.folder / "验收.json").unlink()

    def test_new_campaign_first_requires_proportion_but_legacy_strict_records_are_unchanged(self):
        for flag in ("strict_campaign", "require_campaign_review"):
            self.save("批次.json", {flag: True})
            self.check(1, "--init", "--first")
            manifest = self.folder / "验收.json"
            data = quality.read(manifest)
            self.assertIs(data["require_proportion_review"], True)
            row = data["rows"]["A"]
            self.assertEqual(row["first"]["scene_review"]["proportion"], {"status": "待核", "note": ""})
            row["first"] = self.approved_campaign()
            self.save("验收.json", data)
            self.save("批次.json", {"require_proportion_review": False})
            self.assertIn("整体比例待核", self.check(1))
            del data["require_proportion_review"]
            self.save("验收.json", data)
            before = manifest.read_bytes()
            self.assertNotIn("整体比例", self.check(0, "--strict-campaign"))
            self.assertEqual(before, manifest.read_bytes())
            manifest.unlink()

    def test_standalone_proportion_needs_evidence_and_repair_even_with_hardware_verified(self):
        self.save("批次.json", {"require_proportion_review": True})
        entry = self.approved()
        scene = entry["scene_review"]
        self.record(current=entry)
        self.assertIn("整体比例待核", self.check(1))
        scene["proportion"] = {"status": "待核", "note": "还需放大核对腕掌。"}
        self.record(current=entry)
        self.assertIn("整体比例待核 还需放大核对腕掌。", self.check(1))
        for review in ({"status": "通过", "note": " "}, {"status": "不适用", "note": "已建模。"},
                       {"status": "需修", "note": ""}):
            with self.subTest(review=review):
                scene["proportion"] = review
                self.record(current=entry)
                with self.assertRaisesRegex(ValueError, "scene_review.proportion"):
                    quality.assess(self.folder)
        scene["proportion"] = {"status": "需修", "note": "手机比同平面的手掌大得多，指尖悬空。"}
        self.record(current=entry)
        self.assertIn("返修词", self.check(2))
        entry["fix"] = "保留构图，退开机位重拍，让指尖自然绕过边框。"
        self.record(current=entry)
        with patch.object(quality, "check_hardware") as verify:
            rows, stats = quality.assess(self.folder, require_hardware=True)
            verify.assert_called_once()
        self.assertEqual(stats["current"]["failed"], 1)
        self.assertIn("整体比例需修", quality.describe_entry(rows["A"]["current"]))
        scene["proportion"] = {"status": "通过", "note": PROPORTION}
        self.record(current=entry)
        self.assertIn("整体比例通过 " + PROPORTION, self.check(0))

    def test_new_campaign_deviation_waits_in_cli_and_workflow_until_reviewed(self):
        self.save("批次.json", {"require_campaign_review": True, "strict_campaign": False})
        self.check(1, "--init", "--first")
        data = quality.read(self.folder / "验收.json")
        self.assertIs(data["strict_campaign"], True)
        data["rows"]["A"]["first"] = first = self.approved_campaign()
        first["scene_review"]["proportion"] = {"status": "通过", "note": PROPORTION}
        first["intent"] = {"status": "偏差", "note": "机顶留白少。"}
        self.save("验收.json", data)
        output = self.check(1)
        self.assertIn("原词偏差", output)
        self.assertIn("机顶留白少。", output)
        self.assertIn("待核（商拍与原词有偏差）", output)
        workflow = subprocess.run([sys.executable, "-B", str(SCRIPT.with_name("workflow.py"))],
                                  cwd=self.folder.parents[1], capture_output=True, text=True, check=True)
        for phase in ("首轮", "当前"):
            self.assertIn(f"{phase}通过 0/1 · 待核 1 张", output)
            self.assertIn(f"{phase}通过 0/1 · 待核 1 张", workflow.stdout)
        first["checks"]["持机动作"] = "需修"
        first["fix"] = "松开肘部。"
        self.save("验收.json", data)
        self.assertIn("当前 需修", self.check(1))
        self.assertIn("三维硬件验收未通过", self.check(1, "--require-hardware"))
        (self.folder / "A2.png").write_bytes(b"revised")
        self.save("镜头.json", [{"id": "A", "image": "A2.png"}])
        data["rows"]["A"]["current"] = self.approved_campaign("A2.png")
        data["rows"]["A"]["current"]["scene_review"]["proportion"] = {"status": "通过", "note": PROPORTION}
        self.save("验收.json", data)
        self.assertIn("当前通过 1/1", self.check(0))

    def test_old_campaign_deviation_keeps_its_statistics_and_strict_check_is_read_only(self):
        entry = self.approved_campaign()
        entry["intent"] = {"status": "偏差", "note": "机顶留白少。"}
        self.save("批次.json", {"require_campaign_review": True})
        self.save("验收.json", {"version": 2, "require_campaign_review": True, "rows": {"A": {"first": entry}}})
        before = {f: f.read_bytes() for f in self.folder.iterdir()}
        self.assertIn("当前通过 1/1", self.check(0))
        self.assertIn("当前通过 0/1 · 待核 1 张", self.check(1, "--strict-campaign"))
        self.assertIn("当前通过 1/1", self.check(0))
        self.assertEqual(before, {f: f.read_bytes() for f in self.folder.iterdir()})
        (self.folder / "验收.json").unlink()
        self.check(2, "--strict-campaign", "--init")
        self.assertFalse((self.folder / "验收.json").exists())

    def test_strict_cannot_pass_legacy_records_with_missing_evidence(self):
        self.save("批次.json", {})
        entry = self.approved()
        self.record(current=entry)
        self.assertIn("当前通过 1/1", self.check(0))
        output = self.check(1, "--strict-campaign")
        for label in ("广告视觉冲击力", *quality.CAMPAIGN_REVIEWS.values()):
            self.assertIn(label + "待核", output)
        entry = self.approved_campaign()
        for field in quality.REVIEWS:
            with self.subTest(field=field):
                incomplete = {k: v for k, v in entry.items() if k != field}
                self.save("验收.json", {"rows": {"A": {"current": incomplete}}})
                self.assertIn("当前通过 1/1", self.check(0))
                self.assertIn("当前通过 0/1 · 待核 1 张", self.check(1, "--strict-campaign"))
        self.record(current=entry)
        self.assertIn("当前通过 1/1", self.check(0, "--strict-campaign"))

    def test_strict_in_either_file_keeps_campaign_checks_enabled(self):
        for strict_in_meta in (True, False):
            with self.subTest(strict_in_meta=strict_in_meta):
                self.save("批次.json", {"strict_campaign": strict_in_meta, "require_campaign_review": False})
                entry = self.approved_campaign()
                entry["scene_review"].pop("interaction")
                self.save("验收.json", {"version": 2, "strict_campaign": not strict_in_meta,
                                     "rows": {"A": {"current": entry}}})
                self.assertIn("动作线索待核", self.check(1))

    def test_new_campaign_keeps_enabled_reviews_and_respects_photo_limits(self):
        self.save("批次.json", {"require_campaign_review": True, "require_scene_review": True,
                              "require_texture_review": True})
        self.check(1, "--init")
        data = quality.read(self.folder / "验收.json")
        self.save("批次.json", {"require_scene_review": False, "require_texture_review": False})
        data["rows"]["A"]["current"] = entry = self.approved_campaign()
        scene = entry["scene_review"]
        del scene["use"]
        self.save("验收.json", data)
        output = self.check(1)
        self.assertIn("手机用途待核", output)
        self.assertIn("机身质感待核", output)
        for field, note in {"use": EVIDENCE["use"], **TEXTURE}.items():
            scene[field] = {"status": "通过", "note": note}
        self.save("验收.json", data)
        self.assertIn("当前通过 1/1", self.check(0))
        self.save("../参考限制.json", {entry["sha256"]: {"reason": "仅复盘"}})
        self.assertIn("仅供复盘", self.check(1))
        (self.folder / "A.png").write_bytes(b"replacement")
        self.assertIn("图片内容已变", self.check(1))

    def test_campaign_fields_require_evidence_and_keep_legacy_records_read_only(self):
        entry = self.approved()
        scene = entry["scene_review"]
        scene["ad_impact"] = {"status": "通过", "note": IMPACT}
        self.record(current=entry)
        manifest = self.folder / "验收.json"
        before = manifest.read_bytes()
        self.assertNotIn("缩图第一眼", self.check(0))
        self.save("批次.json", {"require_scene_review": True, "require_campaign_review": True})
        self.assertIn("缩图第一眼与干扰物待核", self.check(1))
        self.assertEqual(before, manifest.read_bytes())
        scene.update({k: {"status": "通过", "note": v} for k, v in CAMPAIGN.items()})
        for field in CAMPAIGN:
            approved = scene.pop(field)
            self.record(current=entry)
            rows, stats = quality.assess(self.folder)
            self.assertEqual(rows["A"]["current"]["scene_review"][field]["status"], "待核")
            self.assertEqual(stats["current"]["pending"], 1)
            for review in ({"status": "不适用", "note": "无"}, {"status": "通过", "note": " "},
                           {"status": "通过"}, {"status": "需修", "note": ""}):
                with self.subTest(field=field, review=review):
                    scene[field] = review
                    self.record(current=entry)
                    with self.assertRaisesRegex(ValueError, "scene_review." + field):
                        quality.assess(self.folder)
            scene[field] = approved
        self.record(current=entry)
        output = self.check(0)
        for note in CAMPAIGN.values():
            self.assertIn(note, output)
        self.assertIn("三维硬件验收未通过", self.check(1, "--require-hardware"))

    def test_campaign_manifest_keeps_impact_and_counts_repairs(self):
        self.save("批次.json", {"require_campaign_review": True, "require_ad_impact": False})
        self.check(1, "--init")
        data = quality.read(self.folder / "验收.json")
        self.assertIs(data["require_campaign_review"], True)
        self.assertIn("ad_impact", data["rows"]["A"]["current"]["scene_review"])
        self.save("批次.json", {})
        data["rows"]["A"]["current"] = entry = self.approved()
        scene = entry["scene_review"]
        scene.update({k: {"status": "通过", "note": v} for k, v in CAMPAIGN.items()})
        self.save("验收.json", data)
        self.assertIn("广告视觉冲击力待核", self.check(1))
        scene["ad_impact"] = {"status": "通过", "note": IMPACT}
        scene["interaction"] = {"status": "待核", "note": ""}
        self.save("验收.json", data)
        self.assertIn("动作线索待核", self.check(1))
        scene["interaction"] = {"status": "需修", "note": "遮机后动作没有变化。"}
        self.save("验收.json", data)
        self.assertIn("返修词", self.check(2))
        entry["fix"] = "让视线回到取景屏。"
        self.save("验收.json", data)
        self.assertIn("动作线索需修", self.check(1))
        self.assertEqual(quality.assess(self.folder)[1]["current"]["failed"], 1)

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
