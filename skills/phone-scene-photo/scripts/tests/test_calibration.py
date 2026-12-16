"""用构造的已知姿态测试投影、窄边和离轴标定。"""
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

available = all(importlib.util.find_spec(m) for m in ("scipy", "numpy"))
if available:
    with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]):
        import calibrate as cam


@unittest.skipUnless(available, "标定需 scipy 和 numpy")
class TestCalibration(unittest.TestCase):
    def test_off_axis_depth_and_center(self):
        c = dict(center=[980, 420], principal=[768,512], distance=600, scale=3., rotation=[0,0,0])
        self.assertEqual(cam.project([0,0,0], c).tolist(), [980.,420.])
        x,y = cam.project([20,10,6], c)
        self.assertAlmostEqual(x, 768+(212+60)/.99)
        self.assertAlmostEqual(y, 512-(92+30)/.99)
        self.assertTrue(cam.view(c)[0] < -36)
        self.assertAlmostEqual(cam.project([10,10,0], dict(c,rotation=[0,0,90]))[1],390)

    def test_recover_portrait_and_landscape(self):
        for center, rot, sides in [([1050,455], [-12,15,-24], ["left","bottom"]),
                                    ([465,608],[18,-3,-86],["top"])]:
            cfg = dict(center=center, rotation=rot, principal=[768,512], scale=3., distance=580.)
            obs = dict(initial=dict(center=[center[0]+5,center[1]-7],
                                   rotation=[rot[0]-7,rot[1]+5,rot[2]+3], scale=2.88),
                       focal_px=1740, marks={}, edges={}, visible=sides)
            for key in ["lens1","lens2","lens3","flash","lidar"]:
                obs["marks"][key] = cam.project(cam.MARKS[key], cfg).tolist()
            for key, pair in cam.edge_lines(cfg).items():
                a,b = pair
                obs["edges"][key] = [(.75*a+.25*b).tolist(), (.25*a+.75*b).tolist()]
            fit, report = cam.solve(obs, (1536,1024))
            self.assertFalse(report["missing_visible"])
            self.assertLess(report["edge_rms_px"], .01)
            self.assertLess(max(report["mark_error_px"].values()), .01)
            for key in ("center","rotation","scale"):
                cam.np.testing.assert_allclose(fit[key],cfg[key],atol=.001)

    def test_invalid_observations(self):
        for data in (dict(marks={"bad":[1,2]},edges={}), dict(marks={}, edges={})):
            with self.assertRaises(ValueError):
                cam.solve(data, (1536,1024))


if __name__ == "__main__":
    unittest.main()
