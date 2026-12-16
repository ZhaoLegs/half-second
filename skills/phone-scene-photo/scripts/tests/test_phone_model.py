"""检查机背各层高度。普通 Python 仅测参数，独立 bpy 进程可测实际网格。"""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
import unittest

spec = spec_from_file_location("phone_model", Path(__file__).resolve().parents[1] / "phone_model.py")
model = module_from_spec(spec)
spec.loader.exec_module(model)

try:
    import bpy
except ImportError:
    bpy = None


class Dimensions(unittest.TestCase):
    def test_envelope(self):
        self.assertEqual((model.WIDTH, model.HEIGHT, model.THICKNESS), (71.9, 150, 8.75))
        self.assertAlmostEqual(model.THICKNESS/2 + model.LENS_Z, 13.64, delta=.02)
        self.assertAlmostEqual(model.PLATEAU_Z - model.THICKNESS/2, 2.78)
        self.assertTrue(model.PLATEAU_Z < model.SENSOR_Z < model.RIM_Z < model.LENS_Z)


@unittest.skipUnless(bpy and bpy.app.background and Path(sys.executable).stem.startswith("python"),
                     "需在独立 Python + bpy 中检查实际网格")
class PhoneMesh(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = model.build_phone()
        bpy.context.view_layer.update()

    @classmethod
    def tearDownClass(cls):
        for obj in cls.root.children:
            mesh = obj.data
            mat = mesh.materials[0]
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.meshes.remove(mesh)
            if not mat.users:
                bpy.data.materials.remove(mat)
        bpy.data.objects.remove(cls.root, do_unlink=True)

    def parts(self, name, count):
        matches = [o for o in self.root.children if o.name.partition(".")[0] == name]
        self.assertEqual(len(matches), count)
        return matches

    def test_optical_layers(self):
        for name, count, z in (("Camera plateau", 1, model.PLATEAU_Z), ("Rim", 3, model.RIM_Z),
                               ("Cover", 3, model.LENS_Z), ("Sensor", 3, model.SENSOR_Z)):
            for obj in self.parts(name, count):
                self.assertAlmostEqual(max((obj.matrix_world @ v.co).z for v in obj.data.vertices),
                                       z, places=4)
        covers = self.parts("Cover", 3)
        self.assertEqual({tuple(round(n, 2) for n in o.location[:2]) for o in covers}, set(model.LENSES))
        for obj in covers:
            self.assertTrue(any(n.type == "FRESNEL" for n in obj.active_material.node_tree.nodes))

    def test_side_clearance(self):
        for obj in self.parts("Side button", 4):
            self.assertAlmostEqual(max(abs((obj.matrix_world @ v.co).x) for v in obj.data.vertices),
                                   36.34, places=4)
        control, = self.parts("Camera control", 1)
        self.assertAlmostEqual(control.location.y, -23.39, places=4)
        self.assertTrue(all((control.matrix_world @ v.co).x < 0 for v in control.data.vertices))


if __name__ == "__main__":
    unittest.main()
