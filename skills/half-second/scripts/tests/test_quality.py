"""在临时批次中核对首轮统计、验收记录与 CLI，不读取项目照片。"""

from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "quality.py"
spec = spec_from_file_location("quality", SCRIPT)
quality = module_from_spec(spec)
spec.loader.exec_module(quality)

DETAILS = {"composition": "构图", "tone": "色调", "stubble": "胡茬"}
WAITING = {"status": "待核", "note": ""}


class QualityTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "试拍 01"
        self.folder.mkdir()
        # 只用作校验文件内容的字节样本。
        self.photo = self.folder / "A1.png"
        self.photo.write_bytes(b"current")
        self.shots = [{"id": "A1", "image": self.photo.name}]
        self.save("镜头.json", self.shots)

    def save(self, filename, data):
        (self.folder / filename).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def cli(self, *args, code=0):
        p = subprocess.run([sys.executable, "-B", str(SCRIPT), str(self.folder), *args],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, code, p.stderr + p.stdout)
        return p.stdout

    def approved(self, filename):
        item = quality.template(self.folder, filename)
        item["checks"] = dict.fromkeys(quality.CRITERIA, "通过")
        item["skin"] = "脸颊有自然纹理，鼻侧阴影连续。"
        item["note"] = "手腕与前臂连贯，手机下角有支撑。"
        item["intent"] = {"status": "符合", "note": "按原词用右手握机，眼睛看向球。"}
        item["composition"] = {"status": "通过", "note": "球场边线绕过持机手，视线前留出空位。"}
        item["tone"] = {"status": "通过", "note": "白衣亮处中性，背阴处带天光的蓝。"}
        item["stubble"] = {"status": "通过", "note": "上唇、下巴和下颌都没有须影。"}
        return item

    def test_new_record_waits_for_each_review_even_after_six_passes(self):
        self.cli("--init", "--first", "--check", code=1)
        data = quality.read(self.folder / "验收.json")
        self.assertEqual(data["version"], 2)
        entry = data["rows"]["A1"]["first"]
        self.assertEqual(len(entry["checks"]), 6)
        for field, label in {"intent": "原词", **DETAILS}.items():
            with self.subTest(field=field):
                self.assertEqual(entry[field], WAITING)
                data["rows"]["A1"]["first"] = {**self.approved(self.photo.name), field: entry[field]}
                self.save("验收.json", data)
                self.assertIn(f"{label}待核", self.cli("--check", code=1))
                rows, stats = quality.assess(self.folder)
                for phase in ("first", "current"):
                    self.assertEqual(rows["A1"][phase][field], WAITING)
                    self.assertEqual(stats[phase]["pending"], 1)
                    self.assertIsNone(stats[phase]["percent"])

    def test_v2_cannot_drop_any_review(self):
        entry = self.approved(self.photo.name)
        for phase in ("first", "current"):
            for field in ("intent", *DETAILS):
                incomplete = {k: v for k, v in entry.items() if k != field}
                self.save("验收.json", {"version": 2, "rows": {"A1": {phase: incomplete}}})
                with self.subTest(phase=phase, field=field), self.assertRaisesRegex(ValueError, field):
                    quality.assess(self.folder)
        self.cli("--check", code=2)

    def test_invalid_version_cannot_bypass_checks(self):
        for version in (True, "2", 0, 3, None):
            self.save("验收.json", {"version": version, "rows": {}})
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, "version"):
                quality.assess(self.folder)

    def test_legacy_records_keep_statistics_without_inventing_reviews(self):
        for header in ({}, {"version": 1}):
            for with_intent in (False, True):
                with self.subTest(header=header, with_intent=with_intent):
                    missing = DETAILS if with_intent else {"intent": "原词", **DETAILS}
                    entry = {k: v for k, v in self.approved(self.photo.name).items() if k not in missing}
                    self.save("验收.json", {**header, "rows": {"A1": {"first": entry}}})
                    before = (self.folder / "验收.json").read_bytes()
                    rows, stats = quality.assess(self.folder)
                    output = self.cli("--check")
                    for phase in ("first", "current"):
                        self.assertEqual(stats[phase]["percent"], 100)
                        for field, label in missing.items():
                            self.assertNotIn(field, rows["A1"][phase])
                            self.assertIn(f"{label}未记录", output)
                    self.assertEqual("原词符合" in output, with_intent)
                    self.assertEqual((self.folder / "验收.json").read_bytes(), before)

    def test_legacy_partial_reviews_are_applied(self):
        base = {k: v for k, v in self.approved(self.photo.name).items() if k not in DETAILS}
        for header in ({}, {"version": 1}):
            for field in DETAILS:
                with self.subTest(header=header, field=field):
                    entry = {**base, field: WAITING}
                    data = {**header, "rows": {"A1": {"current": entry}}}
                    self.save("验收.json", data)
                    _, stats = quality.assess(self.folder)
                    self.assertEqual(stats["current"]["pending"], 1)
                    entry[field] = {"status": "通过", "note": ""}
                    self.save("验收.json", data)
                    with self.assertRaisesRegex(ValueError, field):
                        quality.assess(self.folder)

    def test_details_require_valid_status_and_separate_evidence(self):
        entry = self.approved(self.photo.name)
        entry["fix"] = "保留人物，调整角度。"
        for field in DETAILS:
            invalid = [None, "通过", {}, {"status": "偏差", "note": "与原词有出入。"},
                       {"status": "待核", "note": 123}]
            states = ["通过", "需修"]
            if field == "stubble":
                states.append("不适用")
            else:
                invalid.append({"status": "不适用", "note": "无依据。"})
            for review in invalid:
                with self.subTest(field=field, review=review), self.assertRaisesRegex(ValueError, field):
                    quality.evaluate(self.folder, {**entry, field: review})
            for state in states:
                for change in ({}, {"note": "  "}, {"note": 42}):
                    review = {"status": state, **change}
                    with self.subTest(field=field, review=review), self.assertRaisesRegex(ValueError, field + ".note"):
                        quality.evaluate(self.folder, {**entry, field: review})

    def test_stubble_exemption_and_evidence_are_visible(self):
        entry = self.approved(self.photo.name)
        entry["stubble"] = {"status": "不适用", "note": " 画面中没有男生露脸。 "}
        self.save("验收.json", {"version": 2, "rows": {"A1": {"current": entry}}})
        rows, stats = quality.assess(self.folder)
        self.assertEqual(stats["current"]["percent"], 100)
        output = self.cli("--check")
        for field, label in DETAILS.items():
            status, evidence = entry[field]["status"], entry[field]["note"].strip()
            self.assertEqual(rows["A1"]["current"][field], {"status": status, "note": evidence})
            self.assertIn(f"{label}{status} {evidence}", output)

    def test_detail_repairs_require_fix_and_override_pending_only_for_that_image(self):
        (self.folder / "首轮.jpg").write_bytes(b"original")
        current = self.approved(self.photo.name)
        for field, label in DETAILS.items():
            with self.subTest(field=field):
                first = self.approved("首轮.jpg")
                first["intent"] = WAITING
                first[field] = {"status": "需修", "note": f"{label}与本次要求不符。"}
                with self.assertRaisesRegex(ValueError, "返修词"):
                    quality.evaluate(self.folder, first)
                first["fix"] = f"保留原动作，只调整{label}。"
                self.save("验收.json", {"version": 2, "rows": {"A1": {"first": first, "current": current}}})
                rows, stats = quality.assess(self.folder)
                self.assertEqual(stats["first"]["failed"], 1)
                self.assertEqual(stats["current"]["percent"], 100)
                self.assertEqual(rows["A1"]["first"][field], first[field])
                self.assertEqual(rows["A1"]["current"][field], current[field])
                output = self.cli("--check")
                self.assertIn(f"{label}需修 {first[field]['note']}", output)
                self.assertIn(first["fix"], output)

    def test_intent_needs_a_valid_state_and_its_own_evidence(self):
        entry = self.approved(self.photo.name)
        entry["fix"] = "只调整视线。"
        for intent in (None, "符合", {}, {"status": "通过", "note": "右手握机。"},
                       {"status": "待核", "note": 123}):
            with self.subTest(intent=intent), self.assertRaisesRegex(ValueError, "intent"):
                quality.evaluate(self.folder, {**entry, "intent": intent})
        for state in ("符合", "偏差", "需修"):
            for change in ({}, {"note": "  "}, {"note": 42}):
                intent = {"status": state, **change}
                with self.subTest(intent=intent), self.assertRaisesRegex(ValueError, "intent.note"):
                    quality.evaluate(self.folder, {**entry, "intent": intent})

    def test_optional_detail_deviation_visible_but_hard_requirement_fails(self):
        entry = self.approved(self.photo.name)
        note = "摄影词写右手，画面为左手，用户未限定手别。"
        entry["intent"] = {"status": "偏差", "note": f" {note} "}
        data = {"rows": {"A1": {"current": entry}}}
        self.save("验收.json", data)
        rows, stats = quality.assess(self.folder)
        self.assertEqual(rows["A1"]["current"]["intent"], {"status": "偏差", "note": note})
        self.assertEqual(stats["current"]["percent"], 100)
        self.assertIn(f"原词偏差 {note}", self.cli("--check"))

        entry["intent"] = {"status": "需修", "note": "要求目光追球，画面中却盯着屏幕。"}
        with self.assertRaisesRegex(ValueError, "返修词"):
            quality.evaluate(self.folder, entry)
        entry["fix"] = "保留握姿，视线转向空中的球。"
        self.save("验收.json", data)
        rows, stats = quality.assess(self.folder)
        self.assertEqual(set(rows["A1"]["current"]["checks"].values()), {"通过"})
        self.assertEqual(stats["current"]["failed"], 1)
        output = self.cli("--check", code=1)
        self.assertIn("原词需修", output)
        self.assertIn(entry["intent"]["note"], output)
        self.assertIn(entry["fix"], output)

    def test_repair_overrides_pending_in_either_direction(self):
        entry = self.approved(self.photo.name)
        entry["fix"] = "保留机位和场地，让右手自然握机。"
        for check, intent in (("待核", "需修"), ("需修", "待核"), ("需修", "偏差")):
            entry["checks"]["持机动作"] = check
            entry["intent"] = {"status": intent, "note": "左手握机，右手被挡住。"}
            with self.subTest(check=check, intent=intent):
                self.assertEqual(quality.evaluate(self.folder, entry)["status"], "需修")

    def test_first_intent_is_independent_of_current_intent(self):
        (self.folder / "首轮.jpg").write_bytes(b"original")
        first = self.approved("首轮.jpg")
        first["intent"] = {"status": "需修", "note": "用户指定右手，实际为左手。"}
        first["fix"] = "保留场地和机位，改用右手握机。"
        current = self.approved(self.photo.name)
        self.save("验收.json", {"rows": {"A1": {"first": first, "current": current}}})
        rows, stats = quality.assess(self.folder)
        self.assertEqual(stats["first"]["percent"], 0)
        self.assertEqual(stats["current"]["percent"], 100)
        output = self.cli("--check")
        for phase, item in (("first", first), ("current", current)):
            self.assertEqual(rows["A1"][phase]["intent"], item["intent"])
            self.assertIn(item["intent"]["note"], output)

    def test_skin_observation_required_for_pass_and_repair(self):
        self.assertEqual(quality.CRITERIA[0], "人物与肤质")
        for state in ("通过", "需修"):
            entry = self.approved(self.photo.name)
            entry["checks"]["人物与肤质"] = state
            if state == "需修":
                entry.update(skin="脸颊磨皮过度。", fix="恢复面颊自然纹理。")
            self.assertEqual(quality.evaluate(self.folder, entry)["status"], state)
            del entry["skin"]
            for change in ({}, {"skin": "  "}, {"skin": 42}):
                with self.subTest(state=state, change=change), self.assertRaisesRegex(ValueError, "肤质"):
                    quality.evaluate(self.folder, {**entry, **change})

    def test_pending_skin_cannot_pass(self):
        self.assertEqual(quality.template(self.folder, self.photo.name)["skin"], "")
        self.assertEqual(quality.pending("未登记")["skin"], "")
        entry = self.approved(self.photo.name)
        entry["skin"] = ""
        entry["checks"]["人物与肤质"] = "待核"
        self.save("验收.json", {"rows": {"A1": {"first": entry}}})
        _, stats = quality.assess(self.folder)
        for phase in ("first", "current"):
            self.assertEqual(stats[phase]["passed"], 0)
            self.assertEqual(stats[phase]["pending"], 1)
            self.assertIsNone(stats[phase]["percent"])
        self.cli("--check", code=1)
        entry["checks"]["人物与肤质"] = "不适用"
        self.assertEqual(quality.evaluate(self.folder, entry)["status"], "通过")

    def test_first_and_current_are_independent(self):
        (self.folder / "首轮.jpg").write_bytes(b"original")
        (self.folder / "A2.png").write_bytes(b"unchanged")
        self.shots[0]["initial_render"] = "读屏"
        self.shots.append({"id": "A2", "image": "A2.png"})
        self.save("镜头.json", self.shots)
        self.cli("--init", "--first", "--original", "A1=首轮.jpg")
        data = quality.read(self.folder / "验收.json")
        for row in data["rows"].values():
            for entry in row.values():
                entry.update(self.approved(entry["image"]))
        first = data["rows"]["A1"]["first"]
        first["checks"]["手机与界面"] = "需修"
        first.update(note="只看到机背。", fix="移到肩后看屏。")
        data["rows"]["A2"]["first"]["checks"]["持机动作"] = "不适用"
        self.save("验收.json", data)
        _, stats = quality.assess(self.folder)
        self.assertEqual(stats["first"]["percent"], 50)
        self.assertEqual(stats["current"]["percent"], 100)
        self.assertIn("当前通过 2/2", self.cli("--check"))
        (self.folder / "首轮.jpg").unlink()
        _, stats = quality.assess(self.folder)
        self.assertIsNone(stats["first"]["percent"])
        self.assertEqual(stats["current"]["passed"], 2)

    def test_check_and_no_overwrite(self):
        self.cli("--init", "--first", "--check", code=1)
        entry = self.approved(self.photo.name)
        entry["checks"]["持机动作"] = "需修"
        entry["fix"] = "手指弯扣远侧。"
        self.save("验收.json", {"rows": {"A1": {"first": entry}}})
        before = (self.folder / "验收.json").read_bytes()
        self.cli("--init", code=2)
        self.assertIn(entry["fix"], self.cli("--check", code=1))
        self.assertEqual(before, (self.folder / "验收.json").read_bytes())

    def test_changed_or_missing_photo_never_passes(self):
        self.save("验收.json", {"rows": {"A1": {"first": self.approved("A1.png")}}})
        self.photo.write_bytes(b"changed")
        for change in ("changed", "missing"):
            with self.subTest(change=change):
                if change == "missing":
                    self.photo.unlink()
                rows, stats = quality.assess(self.folder)
                for phase in ("first", "current"):
                    for field in ("intent", *DETAILS):
                        self.assertEqual(rows["A1"][phase][field], WAITING)
                    self.assertIsNone(stats[phase]["percent"])
                    self.assertEqual(stats[phase]["pending"], 1)
                self.cli("--check", code=1)

    def test_requires_six_valid_checks_and_evidence(self):
        entry = self.approved(self.photo.name)
        checks = entry["checks"]
        for problem, changes in (
            ("缺项", {"checks": {k: v for k, v in checks.items() if k != "身体姿态"}}),
            ("未知结论", {"checks": {**checks, "持机动作": "大概"}}),
            ("全不适用", {"checks": dict.fromkeys(quality.CRITERIA, "不适用")}),
            ("无依据", {"note": " "}),
            ("无返修词", {"checks": {**checks, "场景简洁度": "需修"}}),
        ):
            with self.subTest(problem=problem), self.assertRaises(ValueError):
                self.save("验收.json", {"rows": {"A1": {"current": {**entry, **changes}}}})
                quality.assess(self.folder)

    def test_edited_image_and_unrendered_shot_never_count_as_first(self):
        self.shots[0]["base"] = "底图.png"
        self.shots.append({"id": "A2"})
        self.save("镜头.json", self.shots)
        self.cli("--init", "--original", "A1=A1.png", code=2)
        quality.assess(self.folder, init=True, first=True)
        self.assertNotIn("first", quality.read(self.folder / "验收.json")["rows"]["A1"])
        rows, stats = quality.assess(self.folder)
        self.assertEqual(stats["first"]["pending"], 2)
        self.assertIsNone(stats["first"]["percent"])
        self.assertEqual(rows["A2"]["current"]["status"], "待核")

    def test_revision_does_not_inflate_first_pass_rate(self):
        self.folder = self.folder.rename(self.folder.with_name("原始批次-v1"))
        self.cli("--init", "--first")
        (self.folder / "验收.json").unlink()
        self.folder = self.folder.rename(self.folder.with_name("返修批次-v2"))
        self.cli("--init", "--first", code=2)
        self.folder = self.folder.rename(self.folder.with_name("带元数据的批次"))
        self.save("批次.json", {"version": 2})
        self.cli("--init", "--first", code=2)
        _, stats = quality.assess(self.folder, init=True)
        self.assertEqual(set(stats), {"current"})

    def test_hardware_gate_works_for_cli_and_batch_without_changing_first_pass(self):
        self.cli("--init", "--require-hardware", "--first")
        self.save("验收.json", {"version": 2, "rows": {"A1": {"first": self.approved(self.photo.name)}}})
        self.cli("--check")
        self.assertIn("studio", self.cli("--require-hardware", code=1))
        self.save("批次.json", {"require_hardware": True})
        self.assertIn("三维硬件验收未通过", self.cli("--check", code=1))
        _, stats = quality.assess(self.folder)
        self.assertEqual(stats["first"]["passed"], 1)
        self.assertEqual(stats["current"]["failed"], 1)
        self.save("镜头.json", [{**self.shots[0], "visible_face": "none"}])
        self.cli("--check")

    def test_visible_device_cannot_skip_hardware_by_omitting_flag(self):
        self.save("验收.json", {"version": 2, "rows": {"A1": {"current": self.approved(self.photo.name)}}})
        for fields in ({"visible_face": "back"}, {"visible_face": "front"},
                       {"visible_face": "none", "action_plan": {"visible": "side"}}):
            self.save("镜头.json", [{**self.shots[0], **fields}])
            self.assertIn("studio", self.cli("--check", code=1))
        self.save("批次.json", {"profile": "half-second", "require_hardware": False})
        self.save("镜头.json", self.shots)
        self.assertIn("studio", self.cli("--check", code=1))

    def studio(self):
        directory = self.folder / "三维/A1"
        directory.mkdir(parents=True)
        model = self.folder / "机身模型/phone_model.py"
        model.parent.mkdir()
        model.write_bytes(b"model")
        (directory / "phone.blend").write_bytes(b"scene")
        (directory / "phone.png").write_bytes(b"layer")
        (directory / "composite.png").write_bytes(b"composite")
        check = {"original": sha256(self.photo.read_bytes()).hexdigest(),
                 "layer": sha256(b"layer").hexdigest(), "composite": sha256(b"composite").hexdigest()}
        placement = {"original": check["original"], "rotation": [0, 14, -85]}
        render = {"body_mm": [71.9, 150, 8.75], "pose": None, "screen_sha256": None, "settings": placement,
                  "model_sha256": sha256(model.read_bytes()).hexdigest()}
        self.save(directory / "render.json", render)
        self.save(directory / "placement.json", placement)
        self.save(directory / "check.json", check)
        shot = {"id": "A1", "image": "三维/A1/composite.png", "base": self.photo.name,
                "studio": {"directory": "三维/A1", "model_sha256": sha256(model.read_bytes()).hexdigest()}}
        self.save("镜头.json", [shot])
        self.save("批次.json", {"require_hardware": True})
        self.save("验收.json", {"version": 2, "rows": {"A1": {"current": self.approved(shot["image"])}}})
        return directory, shot

    def test_arm_reminder_only_for_current_photo_and_id(self):
        _, shot = self.studio()
        digest = sha256((self.folder / shot["image"]).read_bytes()).hexdigest()
        for key, checksum, expected in (("A1", digest, True), ("N02", digest, False), ("A1", "stale", False)):
            self.save("姿态复核.json", {"images": [{"id": key, "sha256": checksum,
                       "arm_projection": {"right": {"status": "review"}, "left": {"status": "uncertain"}}}]})
            rows, stats = quality.assess(self.folder)
            latest = rows["A1"]["current"]
            self.assertEqual("arm_review" in latest, expected)
            self.assertEqual(latest["status"], "通过")
            self.assertEqual(stats["current"]["percent"], 100)
            self.assertEqual("右前臂投影偏长" in self.cli("--check", "--require-hardware"), expected)

    def test_fresh_capture_keeps_first_even_with_new_studio_base(self):
        _, shot = self.studio()
        for extra, phase in (({}, "current"), ({"capture": "fresh"}, "first"),
                             ({"capture": "fresh", "initial_render": "before"}, "current")):
            self.save("镜头.json", [{**shot, **extra}])
            (self.folder / "验收.json").unlink()
            quality.assess(self.folder, init=True, first=True)
            review = quality.read(self.folder / "验收.json")["rows"]["A1"]
            self.assertEqual(set(review), {phase})
            self.assertEqual(review[phase]["image"], shot["image"])

    def test_fit_evidence_required_even_after_manual_approval(self):
        directory, shot = self.studio()
        self.cli("--check")
        for path in [*directory.iterdir(), self.photo, self.folder / "机身模型/phone_model.py"]:
            data = path.read_bytes()
            path.write_bytes(b"" if path.suffix == ".blend" else b"changed")
            with self.subTest(file=path.name):
                rows, stats = quality.assess(self.folder)
                self.assertEqual(stats["current"]["passed"], 0)
                self.assertIn("hardware_error", rows["A1"]["current"])
            path.write_bytes(data)
        check = quality.read(directory / "check.json")
        check["composite"] = check["original"]
        self.save(directory / "check.json", check)
        (directory / "composite.png").write_bytes(self.photo.read_bytes())
        with self.assertRaisesRegex(ValueError, "相同"):
            quality.check_hardware(self.folder, shot)

    def test_missing_or_wrong_render_hash_invalidates_approved_shot(self):
        directory, shot = self.studio()
        render = quality.read(directory / "render.json")
        for digest in (None, sha256(b"other model").hexdigest()):
            if digest is None:
                del render["model_sha256"]
            else:
                render["model_sha256"] = digest
            self.save(directory / "render.json", render)
            with self.subTest(digest=digest):
                self.assertIn("model_sha256", self.cli("--check", code=1))
                self.assertIn("model_sha256", self.cli("--require-hardware", code=1))
                _, stats = quality.assess(self.folder)
                self.assertEqual(stats["current"]["failed"], 1)
        shot["studio"]["model_sha256"] = render["model_sha256"]
        self.save("镜头.json", [shot])
        self.assertIn("批次机身模型", self.cli("--check", code=1))

    def test_hardware_does_not_replace_visual_acceptance_and_none_cannot_hide_a_render(self):
        directory, shot = self.studio()
        (self.folder / "验收.json").unlink()
        self.cli("--init")
        self.assertIn("待核", self.cli("--require-hardware", code=1))
        self.assertIn("待核", self.cli("--check", code=1))
        self.save("验收.json", {"version": 2, "rows": {"A1": {"current": self.approved(shot["image"])}}})
        self.cli("--require-hardware")
        (directory / "phone.blend").unlink()
        self.save("镜头.json", [{**shot, "visible_face": "none"}])
        self.assertIn("phone.blend", self.cli("--check", code=1))
        self.save("镜头.json", [{**self.shots[0], "visible_face": "none", "action_plan": {"visible": "front"}}])
        self.assertIn("studio", self.cli("--check", code=1))

    def test_preview_wrong_dimensions_texture_and_unbound_settings_fail(self):
        directory, shot = self.studio()
        render = quality.read(directory / "render.json")
        for key, value in [("pose", "preview"), ("screen_sha256", "texture"),
                           ("body_mm", [70, 140, 8]), ("settings", {})]:
            for change in ({**render, key: value}, {k: v for k, v in render.items() if k != key}):
                self.save(directory / "render.json", change)
                with self.subTest(field=key), self.assertRaises(ValueError):
                    quality.check_hardware(self.folder, shot)

    def test_hardware_paths_cannot_escape_batch_or_point_to_another_image(self):
        directory, shot = self.studio()
        for change in [{"studio": {**shot["studio"], "directory": path}} for path in ("../", str(directory))] + [
                {"image": self.photo.name}, {"base": "../other.png"}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                quality.check_hardware(self.folder, {**shot, **change})
        path = directory / "phone.blend"
        path.symlink_to(path.rename(self.folder.parent / "outside.blend"))
        with self.assertRaisesRegex(ValueError, "超出目录"):
            quality.check_hardware(self.folder, shot)

    def test_no_paths_outside_batch(self):
        other = self.folder.parent / "other.png"
        other.write_bytes(b"outside")
        (self.folder / "link.png").symlink_to(other)
        for path in ("../other.png", str(other), "link.png", "镜头.json"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                quality.assess(self.folder, init=True, originals={"A1": path})
        self.assertFalse((self.folder / "验收.json").exists())


if __name__ == "__main__":
    unittest.main()
