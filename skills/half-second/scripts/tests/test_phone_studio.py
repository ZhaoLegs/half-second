"""标定与文件安全回归测试。在独立 bpy 环境里还会验证实际相机投影。"""
from importlib.util import find_spec
import io
import json
import math
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

scripts = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(scripts), *sys.path]):
    import phone_studio as studio


def header(w=720, h=960, alpha=False):
    # 只给读取尺寸和格式的函数提供 PNG 头，不作为实际照片使用。
    return studio.PNG + struct.pack(">I4sIIBB", 13, b"IHDR", w, h, 8, 6 if alpha else 2) + bytes(7)


def config(**changes):
    return dict({"center": [100, 126], "rotation": [0, 0, -90], "scale": 1.5,
                 "protect": "M10 20 L30 40 Q65 5 30 20 Z"}, **changes)


class PhoneStudioTests(unittest.TestCase):
    def test_size_limits(self):
        self.assertEqual(studio.size(header()), (720, 960))
        for image in (header(0), header(17000), header(9000, 9000), b""):
            with self.assertRaises(ValueError):
                studio.size(image)

    def test_calibration_stays_with_photo(self):
        source = header()
        cfg = studio.validate(config(), source)
        self.assertEqual(cfg["original"], studio.digest(source))
        self.assertEqual(studio.validate(cfg, source), cfg)
        with self.assertRaisesRegex(ValueError, "照片"):
            studio.validate(cfg, source + b"different")

    def test_invalid_calibration(self):
        for field, bad in (("center", [720, 20]), ("rotation", [0, float('nan'), 0]),
                           ("distance", 85), ("shadow", [0, 2, -1, .5]), ("scale", True),
                           ("key", [1, 0, 0]), ("blur", -1), ("gain", float("inf")),
                           ("cards", [[0, 0, 0, 1, 1, 1, 1, 1]]),
                           ("shade", ["M1 1 L4 4 L3 4 Z", 3, 2]), ("skew", 1)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                studio.validate(config(**{field: bad}), header())

    def test_paths(self):
        for path in ("", "M1 2 L3 4 L5 6 Z M2 2 Q3 3 4 5 C5 5 6 6 2 2 Z"):
            studio.validate_path(path)
        for path in (None, "M2 3 L4 5", "M2 3 L0 0 Z", "M 5 6 L1 2 C0 0 Z", "<script>", "m0 0z"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                studio.validate_path(path)

    def test_principal_constraints(self):
        for principal in ([720, 30], [35, 960], [-1, 0], [None, 2], [1, 2, 3], None):
            with self.subTest(principal=principal), self.assertRaisesRegex(ValueError, "principal"):
                studio.validate(config(principal=principal, distance=500), header())
        with self.assertRaisesRegex(ValueError, "distance"):
            studio.validate(config(principal=[360, 480]), header())
        with self.assertRaisesRegex(ValueError, "画布"):
            studio.validate(config(principal=[9000, 480], distance=200), header(w=9100))

    def test_layer_padding_and_shift(self):
        cfg = config(distance=610)
        self.assertEqual(studio.frame_shift(cfg), (0, 0))
        self.assertEqual(studio.layer_pixels(cfg), 326)
        self.assertEqual(studio.layer_pixels(dict(cfg, principal=cfg["center"])), 326)
        cfg.update(principal=[360, 480])
        self.assertEqual(studio.frame_shift(cfg), (-260, 354))
        n = studio.layer_pixels(cfg)
        self.assertEqual(n % 2, 0)
        self.assertGreater(n / 2, (85 * cfg["scale"] * 610 + 354 * 85) / (610 - 85))

    def test_off_axis_screen_side(self):
        # 原本侧对镜头，手机在画面左边时露背，移至右边时露屏。
        cfg = config(distance=600, principal=[360, 480], rotation=[0, 90, 0])
        self.assertFalse(studio.screen_visible(cfg))
        self.assertTrue(studio.screen_visible(dict(cfg, center=[650, 480])))
        self.assertTrue(studio.screen_visible(dict(cfg, rotation=[0, 90, 90])))
        self.assertFalse(studio.screen_visible(config(rotation=[0, 0, -90])))
        self.assertTrue(studio.screen_visible(config(rotation=[0, 180, 0])))

    def test_reflections_cli_is_read_only_and_tracks_model_rotation(self):
        with tempfile.TemporaryDirectory() as d:
            photo, settings = Path(d)/"photo.png", Path(d)/"placement.json"
            photo.write_bytes(header())
            studio.save_json(settings, config())  # 正交，机顶朝右
            before = {p: p.read_bytes() for p in Path(d).iterdir()}
            cmd = ["studio", "reflections", str(photo), str(settings)]
            with patch.object(sys, "path", [str(scripts), *sys.path]), \
                    patch.object(sys, "argv", cmd), patch.object(sys, "stdout", io.StringIO()) as log:
                studio.main()
            self.assertEqual(before, {p: p.read_bytes() for p in Path(d).iterdir()})
            probes = json.loads(log.getvalue())["probes"]
            self.assertNotIn("screen", probes)
            for i, (x, y) in enumerate(studio.phone_model.LENSES, 1):
                self.assertEqual(probes[f"lens{i}"]["xyz_mm"][:2], [y, -x])
            self.assertGreater(probes["top_edge"]["xyz_mm"][0], 150)

    def test_reflections_off_axis_front_and_limits(self):
        cfg = studio.validate(config(distance=600, principal=[360, 480], rotation=[0, 180, 0]),
                              header())
        probes = studio.reflections(cfg, 210)["probes"]
        self.assertNotIn("lens1", probes)
        self.assertNotIn("back", probes)
        x, y, z = probes["screen"]["xyz_mm"]
        self.assertLess(x, 0)
        self.assertGreater(y, 0)
        self.assertAlmostEqual(math.hypot(x, y, z), 210, delta=.01)
        for r in (89, 3001, float("nan")):
            with self.assertRaises(ValueError):
                studio.reflections(cfg, r)

    def test_nearest_reflection_card_masks_farther_cards(self):
        cfg = studio.validate(config(rotation=[0, 0, 0], cards=[
            [0, 0, 240, 50, 150, 4, 4, 4],
            [0, 0, 140, 50, 150, .1, .1, .1],
            [0, 0, -120, 200, 200, 2, 2, 2],
            [0, 0, 100, 30, 150, 2, 2, 2],
        ]), header())
        probes = studio.reflections(cfg)["probes"]
        self.assertEqual(probes["back"]["cards_near_first"], [4, 2, 1])
        self.assertEqual(probes["lens1"]["cards_near_first"], [2, 1])

    def test_off_axis_layer_requires_matching_camera(self):
        with tempfile.TemporaryDirectory() as d:
            plate = Path(d) / "phone.png"
            cfg = studio.validate(config(distance=600, principal=[360, 480]), header())
            n = studio.layer_pixels(cfg)
            plate.write_bytes(header(n, n, True))
            with self.assertRaisesRegex(ValueError, "render.json"):
                studio.reuse_layer(plate, cfg)
            studio.save_json(plate.with_name("render.json"), {"settings": cfg})
            self.assertEqual(studio.reuse_layer(plate, dict(cfg, blur=.75)), plate.read_bytes())
            for change in ({"center": [101, 126]}, {"principal": [359, 480]}):
                with self.assertRaisesRegex(ValueError, "fit"):
                    studio.reuse_layer(plate, dict(cfg, **change))
            plate.write_bytes(header(n+2, n+2, True))
            with self.assertRaisesRegex(ValueError, "尺寸"):
                studio.reuse_layer(plate, cfg)

    @unittest.skipUnless(find_spec("bpy"), "仅在独立 bpy 环境验证 Blender 相机")
    def test_blender_projection_in_photo_pixels(self):
        import bpy
        from bpy_extras.object_utils import world_to_camera_view
        from mathutils import Vector
        cfg = studio.validate(config(distance=600, principal=[360, 480],
                                     rotation=[-27, 34, 41], scale=.85), header())
        with tempfile.TemporaryDirectory() as d:
            studio.render(Path(d), cfg, samples=1)
            model_digest = studio.digest((scripts / "phone_model.py").read_bytes())
            render = json.loads((Path(d) / "render.json").read_text(encoding="utf-8"))
            self.assertEqual(render["model_sha256"], model_digest)
            self.assertEqual(bpy.data.objects["Phone • Silver"]["model_sha256"], model_digest)
            scene = bpy.context.scene
            n = scene.render.resolution_x
            cx, cy = cfg["center"]
            ox, oy = cfg["principal"]
            for probe in ((0, 0, 0), (35.95, 75, -4.375), (-35.95, -75, 4.375),
                          (-21.6, 60.65, 8.76), (-3.45, 51.05, 8.76)):
                p = bpy.data.objects["Phone • Silver"].matrix_world @ Vector(probe)
                uv = world_to_camera_view(scene, scene.camera, p)
                self.assertTrue(0 < uv.x < 1 and 0 < uv.y < 1)
                ratio = cfg["distance"] / (cfg["distance"] - p.z)
                self.assertAlmostEqual(cx + (uv.x - .5) * n,
                                       ox + (cx - ox + cfg["scale"] * p.x) * ratio, delta=.001)
                self.assertAlmostEqual(cy + (.5 - uv.y) * n,
                                       oy + (cy - oy - cfg["scale"] * p.y) * ratio, delta=.001)

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "new"
            studio.create_dir(out)
            shot = out / "phone.png"
            shot.write_bytes(header())
            with self.assertRaises(ValueError):
                studio.create_dir(out)
            self.assertEqual(shot.read_bytes(), header())

    def test_same_camera_only(self):
        with tempfile.TemporaryDirectory() as d:
            plate = Path(d) / "phone.png"
            plate.write_bytes(header(200, 200, True))
            cfg = studio.validate(config(), header())
            studio.save_json(plate.with_name("render.json"), {"settings": cfg})
            self.assertEqual(studio.reuse_layer(plate, dict(cfg, gain=.9)), plate.read_bytes())
            self.assertEqual(studio.reuse_layer(plate, dict(cfg, center=[333, 125])), plate.read_bytes())
            for change in ({"scale": 3}, {"rotation": [0,180,0]}, {"cards":[[0,0,130,10,10,1,1,1]]}):
                with self.assertRaisesRegex(ValueError, "fit"):
                    studio.reuse_layer(plate, dict(cfg, **change))

    def test_manual_export_is_portable(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = studio.validate(config(), header())
            out = Path(d)
            studio.compose(out, cfg, header(), header(200, 200, True), None)
            text = (out / "studio.html").read_text(encoding="utf-8")
            self.assertNotIn("/*PHOTO_DATA*/null", text)
            self.assertNotIn(str(out), text)
            self.assertEqual(cfg, json.loads((out / "placement.json").read_text(encoding="utf-8")))
            self.assertFalse((out / "composite.png").exists())


if __name__ == "__main__":
    unittest.main()
