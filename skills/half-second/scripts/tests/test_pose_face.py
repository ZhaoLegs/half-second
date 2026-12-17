"""Run without photos, models, network access, or inference dependencies."""
import hashlib
import importlib.util
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "pose_face.py"
spec = importlib.util.spec_from_file_location("pose_face", SCRIPT)
pose = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pose)


class PoseFaceTest(unittest.TestCase):
    def test_renamed_skill_prefers_current_cache_but_reuses_legacy_models(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            current = root / "half-second/mediapipe"
            legacy = root / "phone-scene-photo/mediapipe"
            self.assertEqual(pose.default_models(root), current)
            legacy.mkdir(parents=True)
            self.assertEqual(pose.default_models(root), current)
            (legacy / "pose.task").touch()
            self.assertEqual(pose.default_models(root), legacy)
            current.mkdir(parents=True)
            self.assertEqual(pose.default_models(root), current)

    def test_model_cache_checked_before_replace_and_reuse(self):
        url = pose.MODEL_INFO["pose"]["url"]
        fake = {"pose": {"url": url, "sha256": hashlib.sha256(b"model").hexdigest()}}
        with tempfile.TemporaryDirectory() as folder, patch.object(pose, "MODEL_INFO", fake), \
                patch.object(pose, "urlopen") as fetch, patch("sys.stderr", io.StringIO()):
            root = Path(folder)
            path = root / "pose.task"
            path.write_bytes(b"old")
            fetch.return_value = io.BytesIO(b"incorrect")
            with self.assertRaisesRegex(ValueError, "校验失败"):
                pose.prepare(root)
            self.assertEqual(path.read_bytes(), b"old")
            fetch.return_value = io.BytesIO(b"model")
            pose.prepare(root)
            self.assertEqual(path.read_bytes(), b"model")
            fetch.reset_mock()
            pose.prepare(root)
            fetch.assert_not_called()
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "版本不符"):
                pose.model(root, "pose")
            fetch.assert_not_called()

    def test_repeat_drift_and_visibility(self):
        def sample(x):
            return {"pose": {"right_elbow": {"xy": [x, 20], "visibility": 0.5, "inside": True}},
                    "face": {"chin": {"xy": [x, -1], "inside": False}}}

        samples = [sample(2), sample(5), {"pose": {}, "face": {}}]
        scores = pose.assess(samples, 100, True)
        joint = scores["right_elbow"]
        self.assertEqual(joint["max_shift_px"], 3)
        self.assertEqual(joint["n_repeat"], 1)
        self.assertIn("可见度低", joint["review"])
        self.assertIn("复测未检全", joint["review"])
        self.assertIn("多人风险，需确认同一人物", joint["review"])
        self.assertNotIn("位置不稳定", joint["review"])
        self.assertIn("位置不稳定", scores["chin"]["review"])
        self.assertIn("画外", scores["chin"]["review"])

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            photo = Path(folder) / "B2-detail.png"
            photo.write_bytes(b"original")
            self.assertEqual(pose.image_id(photo), "B2")
            result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--sources", str(photo),
                                     "--output", str(photo)], text=True, capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("输出已存在", result.stderr)
            self.assertEqual(photo.read_bytes(), b"original")


if __name__ == "__main__":
    unittest.main()
