"""从独立安装和项目内入口运行工作流，不碰真实项目的批次。"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "workflow.py"


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.project = root / "我的 项目"
        self.project.mkdir()
        self.library = self.project / "提示词"
        self.skill = root / "用户" / ".agents" / "skills" / "phone-scene-photo"
        self.script = self.skill / "scripts" / SCRIPT.name
        self.script.parent.mkdir(parents=True)
        (self.skill / "SKILL.md").touch()
        shutil.copyfile(SCRIPT, self.script)
        shutil.copyfile(SCRIPT.with_name("quality.py"), self.script.with_name("quality.py"))

    def invoke(self, *args, cwd=None, check=True):
        return subprocess.run(
            [sys.executable, "-B", str(self.script), *args],
            cwd=cwd or self.project, capture_output=True, text=True, check=check,
        )

    def test_empty_project_read_and_write(self):
        self.assertEqual(self.invoke().stdout.strip(), "批次 0")
        self.assertEqual(list(self.project.iterdir()), [])
        self.invoke("--write")
        index = self.library / "工作流.json"
        self.assertEqual(json.loads(index.read_text(encoding="utf-8"))["batches"], [])
        self.assertEqual(list(self.library.iterdir()), [index])
        self.assertFalse((self.skill.parent / "提示词").exists())
        self.assertFalse((self.skill / "提示词").exists())

    def test_one_install_keeps_two_projects_separate(self):
        batch = self.library / "返程"
        batch.mkdir(parents=True)
        (batch / "镜头.json").write_text('[{"prompt":"等车"}]', encoding="utf-8")
        self.assertIn("返程", self.invoke("--write").stdout)
        index = self.library / "工作流.json"
        original = index.read_bytes()
        other = self.project.parent / "另一个项目"
        other.mkdir()
        self.assertEqual(self.invoke(cwd=other).stdout.strip(), "批次 0")
        self.invoke("--write", cwd=other)
        self.assertEqual(index.read_bytes(), original)
        self.assertEqual(json.loads((other / "提示词" / "工作流.json").read_bytes())["batches"], [])

    def test_project_entry_preserves_existing_batch(self):
        local = self.project / self.skill.name
        self.skill.rename(local)
        link = self.project / ".agents" / "skills" / self.skill.name
        link.parent.mkdir(parents=True)
        link.symlink_to(local, target_is_directory=True)
        self.script = link / "scripts" / SCRIPT.name
        batch = self.library / "街角"
        batch.mkdir(parents=True)
        shots = batch / "镜头.json"
        shots.write_text('[{"id":"A1","prompt":"走过街角"}]', encoding="utf-8")
        catalog = self.library / "镜头库.json"
        catalog.write_text('["街角/镜头.json"]', encoding="utf-8")
        original = (shots.read_bytes(), catalog.read_bytes())
        index = self.library / "工作流.json"
        self.assertIn("写词\t街角\t1 镜", self.invoke().stdout)
        self.assertFalse(index.exists())
        self.invoke("--write")
        [item] = json.loads(index.read_text(encoding="utf-8"))["batches"]
        self.assertEqual(item["batch"], "街角")
        self.assertTrue(item["in_catalog"])
        self.assertEqual((shots.read_bytes(), catalog.read_bytes()), original)

    def test_quality_report_shows_pending_and_flags_invalid_manifest(self):
        batch = self.library / "玻璃房"
        batch.mkdir(parents=True)
        (batch / "镜头.json").write_text('[{"id":"A1","image":"A1.png"}]', encoding="utf-8")
        (batch / "A1.png").write_bytes(b"test image")
        quality = self.script.with_name("quality.py")
        subprocess.run([sys.executable, "-B", str(quality), str(batch), "--init", "--first"],
                       cwd=self.project, capture_output=True, check=True)
        result = self.invoke("--write")
        self.assertIn("首轮通过 0/1", result.stdout)
        self.assertIn("当前通过 0/1", result.stdout)
        [item] = json.loads((self.library / "工作流.json").read_bytes())["batches"]
        self.assertEqual(item["quality"]["current"]["pending"], 1)
        (batch / "验收.json").write_text("{}", encoding="utf-8")
        self.assertIn("验收记录需核对", self.invoke().stdout)

    def test_refuse_write_inside_skill(self):
        for cwd in (self.skill.parent, self.skill, self.script.parent):
            with self.subTest(cwd=cwd):
                result = self.invoke("--write", cwd=cwd, check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("工作项目", result.stderr)
                self.assertFalse((cwd / "提示词").exists())


if __name__ == "__main__":
    unittest.main()
