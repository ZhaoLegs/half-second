"""Exercise the installed CLI with two working folders and an isolated home."""
from hashlib import sha256
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "photo_profile.py"


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


class ProfileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / "本地参考"
        self.batch = self.home / "其他 项目" / "新镜头"
        self.link = self.home / ".config" / "half-second" / "profile.json"
        self.link.parent.mkdir(parents=True)
        self.batch.mkdir(parents=True)
        self.root.mkdir()
        (self.root / "guide.md").write_text("令侧光落在眼下。", encoding="utf-8")
        self.sample = self.root / "image.png"
        self.sample.write_bytes(b"example")
        self.limits = self.root / "limits.json"
        save(self.limits, {})
        self.data = {
            "root": ".", "profile": "personal", "guides": {"entry": "guide.md"},
            "references": {"A": {"path": self.sample.name, "use": "local",
                                  "sha256": sha256(self.sample.read_bytes()).hexdigest()}},
            "exclusions": "limits.json"}
        save(self.root / "profile.json", self.data)
        self.link.symlink_to(self.root / "profile.json")
        self.shots = self.batch / "镜头.json"
        save(self.shots, [{"id": "B", "capture": "fresh", "image": "later.png"}])

    def invoke(self, *args, root=None, fail=False):
        proc = subprocess.run([sys.executable, "-B", str(SCRIPT), *args],
                              cwd=root or self.batch, env=dict(os.environ, HOME=str(self.home)),
                              capture_output=True, text=True)
        self.assertEqual(bool(proc.returncode), fail, proc.stderr)
        return proc.stderr if fail else proc.stdout

    def test_same_private_profile_outside_and_no_writes(self):
        save(self.batch / "profile.json", {"bad": True})
        original = set(self.batch.iterdir())
        other = json.loads(self.invoke())
        self.assertEqual(json.loads(self.invoke(root=self.root)), other)
        self.assertEqual(other["stamp"]["profile"], "personal")
        self.assertEqual(Path(other["references"]["A"]["path"]), self.sample.resolve())
        self.assertEqual(original, set(self.batch.iterdir()))

    def test_private_info_absent_from_standalone(self):
        self.sample.unlink()
        self.invoke(fail=True)
        plain = self.invoke("--standalone")
        self.assertNotIn("本地参考", plain)
        self.link.unlink()
        self.assertEqual(self.invoke(), plain)
        self.assertEqual(json.loads(plain)["stamp"]["profile"], "half-second")

    def test_bad_config_and_changed_images_do_not_silently_fall_back(self):
        self.sample.write_bytes(b"changed")
        self.assertIn("原片已变", self.invoke(fail=True))
        save(self.root / "profile.json", dict(self.data, guides={"entry": "../其他 项目/新镜头/镜头.json"}))
        self.assertIn("超出配置范围", self.invoke(fail=True))
        (self.root / "profile.json").unlink()
        self.invoke(fail=True)

    def test_no_overwrite_and_rule_drift(self):
        self.invoke("--record", self.batch, root=self.root)
        receipt = self.batch / "摄影基准.json"
        first = receipt.read_bytes()
        self.assertNotIn(str(self.home).encode(), first)
        self.invoke("--check", ".")
        self.invoke("--record", ".", fail=True)
        self.invoke("--standalone", "--check", ".", fail=True)
        (self.root / "guide.md").write_text("new", encoding="utf-8")
        self.invoke("--check", ".", fail=True)
        self.assertEqual(receipt.read_bytes(), first)

    def test_rejected_content_and_local_only_copies(self):
        temp = self.batch / "other.png"
        temp.write_bytes(self.sample.read_bytes())
        save(self.shots, [{"id": "B", "planned_references": [temp.name]}])
        self.assertIn("仅供本地", self.invoke("--record", ".", fail=True))
        self.assertFalse((self.batch / "摄影基准.json").exists())
        temp.write_bytes(b"eligible")
        self.invoke("--record", ".")
        save(self.shots, [{"id": "B", "render_references": [temp.name]}])
        for limit in [self.limits, self.batch.parent / "参考限制.json"]:
            save(limit, {sha256(temp.read_bytes()).hexdigest(): {"reason": "复盘"}})
            self.assertIn("仅供复盘", self.invoke("--check", ".", fail=True))
            save(limit, {})
            self.invoke("--check", ".")

    def test_reference_scope_and_wrong_entry(self):
        self.data["references"]["A"]["use"] = "conditional"
        save(self.root / "profile.json", self.data)
        save(self.shots, [{"id": "B", "planned_references": [str(self.sample)]}])
        save(self.batch / "批次.json", {"profile": "other"})
        self.assertIn("入口", self.invoke("--record", ".", fail=True))
        save(self.batch / "批次.json", {"profile": "personal"})
        self.invoke("--record", ".")
        save(self.limits, {sha256(self.sample.read_bytes()).hexdigest(): {"reason": "复盘"}})
        self.invoke("--check", ".", fail=True)

    def test_local_phone_model_is_pinned_independently_of_references(self):
        adapter = self.root / "phone_model.py"
        adapter.write_bytes(b"raise AssertionError('must never import')")
        expected = sha256(adapter.read_bytes()).hexdigest()
        self.data["phone_model"] = {"path": adapter.name, "sha256": expected}
        save(self.root / "profile.json", self.data)
        private = json.loads(self.invoke())
        self.assertEqual(Path(private["phone_model"]["path"]), adapter.resolve())
        self.assertEqual(private["stamp"]["phone_model_sha256"], expected)
        plain = json.loads(self.invoke("--standalone"))
        self.assertNotIn("phone_model", plain)
        other = plain["stamp"]["phone_model_sha256"]
        self.assertNotEqual(other, expected)
        self.invoke("--record", ".")
        archive = self.batch / "机身模型" / "phone_model.py"
        archive.parent.mkdir()
        shutil.copyfile(adapter, archive)
        for capture in ("fresh", "edit"):
            shot = {"id": "A1", "capture": capture, "studio": {"model_sha256": expected}}
            save(self.shots, [shot])
            self.invoke("--check", ".")
            shot["studio"]["model_sha256"] = other
            save(self.shots, [shot])
            self.assertIn("渲染记录与指定手机模型不一致", self.invoke("--check", ".", fail=True))
        shutil.copyfile(SCRIPT.with_name("phone_model.py"), archive)
        self.assertIn("归档与指定手机模型不一致", self.invoke("--check", ".", fail=True))
        adapter.write_bytes(b"changed")
        self.assertIn("指定手机模型已变", self.invoke(fail=True))
        adapter.unlink()
        self.invoke(fail=True)
        self.invoke("--standalone")

    def test_skill_entry_is_packaged_and_fingerprinted(self):
        # Install a minimal independent copy. Keep the original package read-only.
        dest = self.home / "team" / "half-second"
        shutil.copytree(SCRIPT.parents[1], dest,
                        ignore=shutil.ignore_patterns("*.jpg", "*.webp", "__pycache__"))
        script = dest / "scripts/photo_profile.py"
        cmd = [sys.executable, "-B", str(script), "--standalone"]
        context = dict(cwd=self.batch, env=dict(os.environ, HOME=str(self.home)))
        info = json.loads(subprocess.check_output(cmd, **context))
        guide = dest / "SKILL.md"
        self.assertEqual((Path(info["skill"]) / "SKILL.md").resolve(), guide.resolve())
        self.assertEqual(info["references"], {})
        subprocess.check_call(cmd + ["--record", "."], **context, stdout=subprocess.DEVNULL)
        guide.write_text("更新取景偏好", encoding="utf-8")
        result = subprocess.run(cmd + ["--check", "."], **context,
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("摄影基准与批次记录不同", result.stderr)

    def test_original_roles_and_review(self):
        save(self.batch / "批次.json", {"require_original_refs": True})
        self.assertIn("original_refs", self.invoke("--record", ".", fail=True))
        shot = {"id": "B", "capture": "fresh", "original_refs": {"composition": "A", "light": "A"},
                "reference_plan": "A 看窗光和近肘余量", "skin_reference": {"mode": "local", "source": "A"}}
        save(self.shots, [shot])
        self.invoke("--record", ".")
        self.invoke("--check", ".")
        self.assertIn("reference_review", self.invoke("--check", ".", "--review", fail=True))
        shot["reference_review"] = {"composition": "A 近肘有余量，本镜切边",
                                    "light": "A 颧骨高光更窄", "next": "机位退后"}
        save(self.shots, [shot])
        self.invoke("--check", ".", "--review")
        shot["reference_review"]["light"] = "A2 更窄"
        save(self.shots, [shot])
        self.assertIn("reference_review.light", self.invoke("--check", ".", "--review", fail=True))

    def test_unverified_plan_or_mismatched_light(self):
        shot = {"id": "B", "original_refs": {"composition": "A", "light": "A"}, "reference_plan": "A 看窗光"}
        for fields, message in [
            ({"original_refs": {"composition": "B", "light": "A"}}, "外部原图"),
            ({"reference_plan": "A1 看窗光"}, "未说明"),
            ({"reference_plan": "A、A"}, "具体观察"),
            ({"skin_reference": {"mode": "local", "source": "B"}}, "须与 light 一致"),
        ]:
            with self.subTest(fields=fields):
                save(self.shots, [dict(shot, **fields)])
                self.assertIn(message, self.invoke("--record", ".", fail=True))

    def test_generated_sources_cannot_join_original_catalog(self):
        save(self.root / "profile.json", dict(self.data, archive_sha256=[sha256(b"example").hexdigest()]))
        self.assertIn("外部原图", self.invoke(fail=True))
        self.data["references"]["A"]["origin"] = "generated"
        save(self.root / "profile.json", self.data)
        self.assertIn("外部原图", self.invoke(fail=True))
        self.assertEqual(json.loads(self.invoke("--standalone"))["references"], {})

    def test_archive_only_for_requested_identity_and_edits_respect_local(self):
        save(self.root / "profile.json", dict(self.data, archive_sha256=[sha256(b"old").hexdigest()]))
        copy = self.batch / "copy.png"
        copy.write_bytes(b"old")
        shot = {"id": "B", "capture": "fresh", "planned_references": [copy.name],
                "reference_roles": {copy.name: "身份"}}
        save(self.shots, [shot])
        self.assertIn("身份续拍", self.invoke("--record", ".", fail=True))
        shot["identity_request"] = "保留上次的人物"
        save(self.shots, [shot])
        self.invoke("--record", ".")
        save(self.shots, [{"id": "B", "skin_reference": {"mode": "local", "source": copy.name}}])
        self.assertIn("仅供复盘", self.invoke("--check", ".", fail=True))
        copy.write_bytes(self.sample.read_bytes())
        save(self.shots, [dict(shot, capture="edit")])
        self.assertIn("仅供本地", self.invoke("--check", ".", fail=True))


if __name__ == "__main__":
    unittest.main()
