# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy>=1.26,<2", "scipy>=1.11,<1.18"]
# ///
"""在原片像素坐标中联合拟合银色机身。输入测量记录，输出工作台参数和误差，不改图。"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares

from phone_model import HEIGHT, WIDTH, LENSES, LENS_Z, SENSOR_Z
from phone_studio import create_dir, save_json, size, validate

# mm，镜片正面与机背有高差。机身边缘的观测在直线段上，避开按钮和圆角。
MARKS = dict(zip(("lens1", "lens2", "lens3"), [(*xy, LENS_Z) for xy in LENSES]))
MARKS.update(flash=(22.12, 61.16, SENSOR_Z), lidar=(22.12, 40.83, SENSOR_Z),
             usb=(0, -75.13, -.33), power=(-36.34, 19.47, 0),
             action=(36.34, 40.71, 0), plus=(36.34, 26.56, 0),
             minus=(36.34, 12.37, 0))
EDGES = {"left": (-1, 0), "right": (1, 0), "top": (0, 1), "bottom": (0, -1)}


def rotation(angles):
    x, y, z = np.radians(angles)
    a, b, c = np.cos([x, y, z])
    d, e, f = np.sin([x, y, z])
    return np.array([[c, -f, 0], [f, c, 0], [0, 0, 1]]) @ np.array(
        [[b, 0, e], [d*e, a, -d*b], [-a*e, d, a*b]])


def project(points, config):
    """完整画幅针孔模型。与工作台的裁切渲染共用世界原点、轴序和主点。"""
    p = np.asarray(points) @ rotation(config["rotation"]).T
    center = np.asarray(config["center"])
    offsets = p[..., :2] * [config["scale"], -config["scale"]]
    dist = config.get("distance", 0)
    if not dist:
        return center + offsets
    origin = np.asarray(config.get("principal", center))
    return origin + (center - origin + offsets) / (1 - p[..., 2:3] / dist)


def view(config):
    """相机在手机局部坐标中的位置，用于区分可见窄边，避免镜像解。"""
    c = np.asarray(config["center"])
    px, py = (np.asarray(config["principal"]) - c) / config["scale"]
    return np.array([px, -py, config["distance"]]) @ rotation(config["rotation"])


def edge_lines(config):
    # 每个截面在相机一侧的切线是轮廓。含机身弧形倒角引起的可见厚度差。
    eye = view(config)
    profile = [(-4.33, 1.3), (-3.87, 1.12), (-3.79, .75), (-3.58, .41),
               (-3.32, .18), (-3.04, .04), (-2.78, 0), (1.923, 0)]
    for a in np.arange(1, 13)*math.pi/24:
        profile.append((1.923+2.4*math.sin(a), 2.4*(1-math.cos(a))))
    lines = []
    for x, y in EDGES.values():
        half = (abs(x)*WIDTH + abs(y)*HEIGHT)/2
        z, inset = max(profile, key=lambda pair:
                       (half-pair[1]-x*eye[0]-y*eye[1])/(eye[2]-pair[0]))
        lines.append([[x*(half-inset)+y*t, y*(half-inset)-x*t, z] for t in (-20,20)])
    return dict(zip(EDGES, project(lines, config)))


def errors(observations, config):
    marks = observations["marks"]
    uv = project([MARKS[k] for k in marks], config)
    residual = {k: point-np.array(marks[k]) for k, point in zip(marks, uv)}
    lines = edge_lines(config)
    for name, points in observations["edges"].items():
        a, b = lines[name]
        direction = b-a
        normal = direction[::-1]*[1, -1] / np.linalg.norm(direction)
        if normal @ (a - config["center"]) < 0:
            normal = -normal
        # 正值为新机身超出旧边，负值为旧机身可能外露。
        residual[name] = (a - np.asarray(points)) @ normal
    return residual


def solve(data, wh):
    w, h = wh
    marks, edges = data["marks"], data["edges"]
    if not marks.keys() <= MARKS.keys() or not edges.keys() <= EDGES.keys():
        raise ValueError("未知标记或边名")
    if len(marks) < 3 or len(edges) < 2 or not any(k.startswith("lens") for k in marks):
        raise ValueError("需至少三处标记（含镜头）和两条可见机身直边")
    coords = list(marks.values()) + [p for pts in edges.values() for p in pts]
    if not all(len(v) for v in edges.values()) or not all(
            len(p) == 2 and 0 <= p[0] < w and 0 <= p[1] < h for p in coords):
        raise ValueError("请用原图内的像素坐标，缺失的边直接省略")
    initial = data["initial"]
    focal = float(data["focal_px"])
    principal = data.get("principal", [w/2, h/2])
    sides = data.get("visible", [])
    if not all(s in EDGES for s in sides) or {"left","right"} <= set(sides) or {"top","bottom"} <= set(sides):
        raise ValueError("可见边互相矛盾")
    if not 0 < focal <= 1e6 or not 0 <= data.get("margin", 0) <= 3:
        raise ValueError("焦距或轮廓余量超出范围")

    def unpack(p):
        return dict(center=list(p[:2]), rotation=list(p[2:5]), scale=p[5],
                    principal=principal, distance=focal/p[5])

    def objective(p):
        cfg = unpack(p)
        eye = view(cfg)
        if eye[2] <= 20:
            return np.full(2*len(marks) + len(coords)-len(marks) + len(sides), 1e5)
        diff = errors(data, cfg)
        # 轮廓漏出会出现两条并行机边。对漏边加权，不通过拉伸机身消除误差。
        lines = [np.minimum(v-data.get("margin", 0), 3*v) if k in EDGES else v
                 for k,v in diff.items()]
        for s in sides:
            x, y = EDGES[s]
            gap = eye[0]*x + eye[1]*y - (abs(x)*WIDTH+abs(y)*HEIGHT)/2
            lines.append([min(0., gap/eye[2]-.025) * p[5]*18])
        return np.concatenate(lines)

    a, b, c = initial["rotation"]
    bounds = ([0, 0, -83, -83, c-35, max(.1, focal/50000)],
              [w-1, h-1, 83, 83, c+35, min(20, focal/200)])
    candidates = []
    for i,j in [(a,b), (20,25), (-20,25), (20,-25), (-20,-25)]:
        seed = [*initial["center"], i, j, c, initial["scale"]]
        fit = least_squares(objective, seed, bounds=bounds, x_scale="jac",
                            loss="soft_l1", f_scale=2, max_nfev=160)
        if fit.success and view(unpack(fit.x))[2] > 20:
            candidates.append(fit)
    if not candidates:
        raise ValueError("无法获得机背朝向镜头的有效解，检查测点与初值")
    best = min(candidates, key=lambda result: result.cost)
    cfg = unpack(best.x.tolist())
    residual = errors(data, cfg)
    eye = view(cfg)
    visible = [k for k,(x,y) in EDGES.items()
               if eye[0]*x + eye[1]*y > (abs(x)*WIDTH+abs(y)*HEIGHT)/2]
    diff = np.concatenate([residual[k] for k in edges])
    report = dict(focal_px=focal, visible=visible, missing_visible=sorted(set(sides)-set(visible)),
                  mark_error_px={k:round(float(np.linalg.norm(residual[k])),3) for k in marks},
                  edge_signed_px={k:residual[k].round(3).tolist() for k in edges},
                  edge_rms_px=round(float(np.mean(diff**2)**.5),3),
                  max_undercoverage_px=round(max(0., float(-min(diff))),3))
    return cfg, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photo", type=Path)
    parser.add_argument("observations", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        photo = args.photo.read_bytes()
        data = json.loads(args.observations.read_text(encoding="utf-8"))
        cfg, report = solve(data, size(photo))
        params = validate({"protect":"", **data.get("lighting", {}), **cfg}, photo)
        create_dir(args.out)
        save_json(args.out/"placement.json", params)
        save_json(args.out/"projection.json", report)
        save_json(args.out/"measurements.json", data)
        print(json.dumps(report, ensure_ascii=False))
    except (KeyError, TypeError, OSError, ValueError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
