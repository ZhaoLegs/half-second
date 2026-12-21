"""Run without photos, models, network access, or inference dependencies."""
import hashlib
import importlib.util
import io
import json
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

    @staticmethod
    def arm_sample(right_wrist=500):
        pts = {}
        for side, y, end in (("right", 260, right_wrist), ("left", 440, 400)):
            for joint, x in (("shoulder", 200), ("elbow", 300), ("wrist", end)):
                pts[f"{side}_{joint}"] = {"xy": [x, y], "visibility": .95, "inside": True}
        return {"pose": pts, "pose_count": 1}

    def test_arm_projection_needs_three_consistent_measurements(self):
        samples = [self.arm_sample(x) for x in (500, 505, 495)]
        arms = pose.arm_projections(samples, (1000, 720), False)
        self.assertEqual(arms["right"]["status"], "review")
        self.assertEqual(arms["right"]["ratios"], [2, 2.05, 1.95])
        self.assertEqual(arms["left"]["status"], "measured")
        samples[-1] = self.arm_sample(460)
        self.assertEqual(pose.arm_projections(samples, (1000, 720), False)["right"]["status"], "measured")

    def test_arm_projection_does_not_classify_uncertain_landmarks(self):
        for case in ("multi", "absent", "edge", "drift", "occluded", "outside", "short", "missing_repeat"):
            samples = [self.arm_sample() for _ in range(3)]
            pts = samples[-1]["pose"]
            if case == "edge":
                pts["right_wrist"]["xy"][1] = 2
            elif case == "absent":
                del pts["right_elbow"]
            elif case == "drift":
                pts["right_wrist"]["xy"][0] += 70
            elif case == "occluded":
                pts["right_shoulder"]["visibility"] = .4
            elif case == "outside":
                pts["right_elbow"]["inside"] = False
            elif case == "short":
                for sample in samples:
                    sample["pose"]["right_elbow"]["xy"][0] = 204
            elif case == "missing_repeat":
                samples.pop()
            with self.subTest(case=case):
                arm = pose.arm_projections(samples, (1000, 720), case == "multi")["right"]
                self.assertEqual(arm["status"], "uncertain")
                self.assertNotIn("ratios", arm)

    def test_batch_uses_manifest_ids_for_same_name_composites(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            manifest = root / "镜头.json"
            (root / "A1-flat.png").touch()
            self.assertEqual(pose.batch_inputs(root), [("A1", root / "A1-flat.png")])
            rows = [{"id": key, "image": f"三维/{key}/composite.png", "base": "ignored.png"}
                    for key in ("N01", "N02")]
            rows.extend([{"id": "N03", "base": "other.jpg"}, {"id": "N04"}])
            manifest.write_text(json.dumps(rows), encoding="utf-8")
            self.assertEqual(pose.batch_inputs(root), [
                ("N01", root / "三维/N01/composite.png"), ("N02", root / "三维/N02/composite.png"),
                ("N03", root / "other.jpg"), ("N04", root / "底片/N04.png")])
            for invalid in ([rows[0]] * 2, [{"id": "N01", "image": "../other.png"}],
                            [{"id": "N01", "image": str(root / "photo.png")}]):
                manifest.write_text(json.dumps(invalid), encoding="utf-8")
                with self.assertRaises(ValueError):
                    pose.batch_inputs(root)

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
