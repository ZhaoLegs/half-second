# /// script
# requires-python = ">=3.11,<3.12"
# dependencies = ["bpy==4.3.0", "numpy<2"]
# ///
"""三维摄影道具。用独立 Python + bpy 建模渲染，在本地浏览器合成到照片副本。"""
import argparse
import base64
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

import phone_model

TEMPLATE = Path(__file__).with_name("studio.html")
PNG = b"\x89PNG\r\n\x1a\n"


def size(data):
    if data[:8] != PNG or len(data) < 33 or data[12:16] != b"IHDR":
        raise ValueError("请用已按显示方向保存的 sRGB PNG")
    w, h = struct.unpack(">II", data[16:24])
    if not w or not h or w*h > 48_000_000 or max(w, h) > 16384:
        raise ValueError("图片尺寸异常或超出本地画布范围")
    return w, h


def digest(data):
    return hashlib.sha256(data).hexdigest()


def vector(values, n, low, high):
    return isinstance(values, list) and len(values) == n and all(
        type(x) in (int, float) and low <= x <= high for x in values)


def validate_path(path):
    # Canvas 的 Path2D 会静默截断部分错误路径。只接收绝对坐标的闭合轮廓。
    if not isinstance(path, str):
        raise ValueError("protect 需要原图坐标的手指遮挡路径，无遮挡时显式填空字符串")
    count, opened, edges = 0, False, 0
    for token in re.findall(r"-?(?:\d+\.?\d*|\.\d+)|[^\s,]", path):
        if count:
            if token.isalpha() or not -65536 <= float(token) <= 65536:
                raise ValueError("遮挡路径坐标无效")
            count -= 1
        elif token == "M" and not opened:
            count, opened, edges = 2, True, 0
        elif opened and token in ("L", "Q", "C"):
            edges += 1
            count = {"L": 2, "Q": 4, "C": 6}[token]
        elif token == "Z" and opened and edges >= 2:
            opened = False
        else:
            raise ValueError("轮廓请按 M、L/Q/C、Z 写出每段绝对坐标并闭合")
    if opened or count:
        raise ValueError("遮挡路径未闭合")


def validate(cfg, photo):
    w, h = size(photo)
    if not isinstance(cfg, dict):
        raise ValueError("参数应为 JSON 对象")
    unknown = cfg.keys() - {"original", "center", "rotation", "scale", "distance", "principal",
                            "key", "exposure", "protect", "shadow", "blur", "gain", "cards", "shade"}
    if unknown:
        raise ValueError(f"不支持的参数 {sorted(unknown)}")
    if cfg.get("original", digest(photo)) != digest(photo):
        raise ValueError("照片与原始记录不一致，请重新标定")
    cfg["original"] = digest(photo)
    defaults = {"key": [-250, 300, 220], "exposure": 0, "distance": 0,
                "shadow": [2, 3, 5, .4], "blur": .45, "gain": 1}
    for k, v in defaults.items():
        cfg.setdefault(k, v)
    if (not vector(cfg.get("center"), 2, 0, max(w, h))
            or cfg["center"][0] >= w or cfg["center"][1] >= h):
        raise ValueError("center 须在原图内，单位像素")
    if not vector(cfg.get("rotation"), 3, -360, 360):
        raise ValueError("rotation 需要 X、Y、Z 三个角度")
    if not vector(cfg.get("key"), 3, -2000, 2000) or math.hypot(*cfg["key"]) < 110:
        raise ValueError("key 是相对机身中心的灯位，请放在机身之外")
    for k, low, high in (("scale", .1, 20), ("gain", .25, 2), ("blur", 0, 12),
                         ("distance", 0, 50000), ("exposure", -8, 8)):
        if not vector([cfg.get(k)], 1, low, high):
            raise ValueError(f"{k} 需要 {low} 到 {high} 之间的数值")
    if 0 < cfg["distance"] < 200:
        raise ValueError("distance 用 0 表示正交，透视相机距离至少 200 mm")
    if "principal" in cfg:
        point = cfg["principal"]
        if not vector(point, 2, 0, max(w, h)) or point[0] >= w or point[1] >= h:
            raise ValueError("principal 须为原图内的相机主点 [x, y]，单位像素")
        if not cfg["distance"]:
            raise ValueError("principal 需要透视相机，请设置 distance")
        layer_pixels(cfg)
    s = cfg["shadow"]
    if not vector(s, 4, -100, 100) or s[2] < 0 or not 0 <= s[3] <= 1:
        raise ValueError("shadow 需要 [偏移X, 偏移Y, 模糊半径, 浓度0至1]")
    validate_path(cfg.get("protect"))
    if "shade" in cfg:
        shade = cfg["shade"]
        if (not isinstance(shade, list) or len(shade) != 3 or not vector(shade[1:], 2, 0, 100)
                or shade[2] > 1):
            raise ValueError("shade 需要 [遮光路径, 模糊半径, 浓度0至1]")
        validate_path(shade[0])
    cards = cfg.get("cards", [])
    if not isinstance(cards, list) or len(cards) > 16:
        raise ValueError("cards 应为至多 16 块反光板的列表")
    for card in cards:
        if (not vector(card, 8, -3000, 3000) or math.hypot(*card[:3]) < 90
                or min(card[3:5]) <= 0 or not vector(card[5:], 3, 0, 100)):
            raise ValueError("反光板需要 [X, Y, Z, 宽, 高, R, G, B]，请放在机身之外")
    return cfg


def create_dir(out):
    if out.is_symlink() or (out.exists() and (not out.is_dir() or any(out.iterdir()))):
        raise ValueError(f"保留已有文件，请为此次输出选一个空目录 {out}")
    out.mkdir(parents=True, exist_ok=True)


def save_json(path, content):
    path.write_text(json.dumps(content, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8")


def frame_shift(cfg):
    """手机中心相对主点的偏移，像素，向右和向上为正。旧工程以手机为光轴。"""
    if "principal" not in cfg:
        return 0, 0
    cx, cy = cfg["center"]
    ox, oy = cfg["principal"]
    return cx - ox, oy - cy


def layer_pixels(cfg):
    # 机身和镜头包围球半径小于 85 mm。前后深度会把离轴偏移也放大。
    half = math.ceil(90 * cfg["scale"] + 5)
    distance = cfg.get("distance", 0)
    if distance:
        offset = max(map(abs, frame_shift(cfg)))
        half = math.ceil((half * distance + offset * 85) / (distance - 85))
    if (2 * half) ** 2 > 48_000_000:
        raise ValueError("透视图层超过画布上限，请检查 scale、distance 和 principal")
    return 2 * half


def screen_visible(cfg):
    # 机背法向量为 Rz Rx Ry (0,0,1)。离轴时应从实际相机位置判断正反面。
    ax, ay, az = map(math.radians, cfg["rotation"])
    nz = math.cos(ax) * math.cos(ay)
    if "principal" not in cfg:
        return nz < -1e-6
    ux, uy = math.sin(ay), -math.sin(ax) * math.cos(ay)
    nx = ux * math.cos(az) - uy * math.sin(az)
    ny = ux * math.sin(az) + uy * math.cos(az)
    dx, dy = frame_shift(cfg)
    return nz * cfg["distance"] - (nx * dx + ny * dy) / cfg["scale"] < -phone_model.THICKNESS / 2


def reflection_cards(point, ray, cards):
    """理想镜面射线穿过的反光板序号，从近到远，由 1 起算。"""
    hits = []
    for i, card in enumerate(cards, 1):
        x, y, z, width, height = card[:5]
        # 每块板的法线指向机身原点，且反射起点始终在板的内侧。
        denom = sum(a*b for a, b in zip(card[:3], ray))
        if denom <= 1e-9:
            continue
        t = sum(a*(a-b) for a, b in zip(card[:3], point)) / denom
        dx, dy, dz = (p + t*r - c for p, r, c in zip(point, ray, card[:3]))
        # 对应 render 的 to_track_quat('Z', 'Y')。局部 X 在水平面内。
        u = (y*dx - x*dy) / math.hypot(x, y) if x or y else dx
        if abs(u) <= width/2 and dx*dx + dy*dy + dz*dz - u*u <= (height/2)**2:
            hits.append((t, i))
    return [index for _, index in sorted(hits)]


def reflections(cfg, radius=180):
    """只读布光提示。返回朝向相机的采样面在指定球面上的反射落点，单位毫米。"""
    if not 90 <= radius <= 3000:
        raise ValueError("反射半径应在 90 至 3000 毫米之间")
    ax, ay, az = map(math.radians, cfg["rotation"])
    cx, cy, cz = map(math.cos, (ax, ay, az))
    sx, sy, sz = map(math.sin, (ax, ay, az))

    def world(x, y, z):
        # 同 fit，依次绕 Y、X、Z 旋转。
        x, z = cy*x + sy*z, cy*z - sy*x
        y, z = cx*y - sx*z, cx*z + sx*y
        return cz*x - sz*y, sz*x + cz*y, z

    dx, dy = frame_shift(cfg)
    eye = (-dx/cfg["scale"], -dy/cfg["scale"], cfg["distance"])
    probes = {}

    def sample(name, xyz, normal):
        p, n = world(*xyz), world(*normal)
        v = [a-b for a, b in zip(eye, p)] if eye[2] else [0, 0, 1]
        distance = math.hypot(*v)
        cosine = sum(a*b for a, b in zip(v, n)) / distance
        if cosine <= 1e-6:
            return
        ray = [2*cosine*a - b/distance for a, b in zip(n, v)]
        dot = sum(a*b for a, b in zip(p, ray))
        t = math.sqrt(dot*dot + radius**2 - sum(a*a for a in p)) - dot
        probes[name] = {
            "xyz_mm": [round(a+t*b, 2) for a, b in zip(p, ray)],
            "cards_near_first": reflection_cards(p, ray, cfg.get("cards", [])),
        }

    for i, (x, y) in enumerate(phone_model.LENSES, 1):
        sample(f"lens{i}", (x, y, phone_model.LENS_Z), (0, 0, 1))
    sample("plateau", (12, 51, phone_model.PLATEAU_Z), (0, 0, 1))
    sample("back", (0, 0, phone_model.THICKNESS/2), (0, 0, 1))
    sample("screen", (0, 0, -phone_model.THICKNESS/2), (0, 0, -1))
    # 中框直段和朝镜头一面的约 45° 倒角，位置取自 Chassis 轮廓。
    k = math.sqrt(.5)
    front = screen_visible(cfg)
    inset, z, nz = (.41, -3.58, -k) if front else (2.4*(1-k), 1.923+2.4*k, k)
    for name, x, y in (("left", -1, 0), ("right", 1, 0), ("top", 0, 1), ("bottom", 0, -1)):
        half = (phone_model.WIDTH if x else phone_model.HEIGHT)/2
        sample(name+"_side", (x*half, y*half, 1), (x, y, 0))  # 避开底部接口
        sample(name+"_edge", (x*(half-inset), y*(half-inset), z), (x*k, y*k, nz))
    return {"radius_mm": radius, "probes": probes}


def reuse_layer(path, cfg):
    layer = path.read_bytes()
    w, h = size(layer)
    if w != h or layer[25] != 6:
        raise ValueError("复用图层应为正方形 RGBA PNG")
    info = path.with_name("render.json")
    if "principal" in cfg and not info.exists():
        raise ValueError("离轴图层缺少 render.json，请用 fit 重新渲染")
    if info.exists():
        record = json.loads(info.read_text(encoding="utf-8"))
        if not isinstance(record, dict) or not isinstance(record.get("settings"), dict):
            raise ValueError("图层目录的 render.json 缺少渲染设置")
        settings = record["settings"]
        for key in ("rotation", "scale", "distance", "principal", "exposure", "key", "cards"):
            if settings.get(key) != cfg.get(key):
                raise ValueError(f"{key} 与图层渲染设置不同，请用 fit 重新渲染")
        if "principal" in cfg and (settings.get("center") != cfg["center"] or w != layer_pixels(cfg)):
            raise ValueError("离轴机身位置或图层尺寸变化，请用 fit 重新渲染")
    return layer


def render(out, cfg, *, screen=None, pose=None, pixels=800, samples=16):
    # 只在 CLI 的独立 bpy 进程建一个空场景，不在用户的 Blender 窗口里运行。
    import bpy
    from mathutils import Matrix, Vector

    if not bpy.app.background or Path(sys.executable).stem.lower() == "blender":
        raise RuntimeError("请在独立的 Python 进程中运行")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = .001
    scene.render.engine = "CYCLES"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 4
    scene.cycles.seed = 23
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = cfg.get("exposure", 0)
    scene.world = bpy.data.worlds.new("Skylight")
    scene.world.color = (.245, .28, .335)
    model_sha256 = digest(Path(phone_model.__file__).read_bytes())
    root = phone_model.build_phone(screen)
    root["model_sha256"] = model_sha256
    target = Vector((0, 0, 0))
    basis = Matrix.Identity(3)
    span = 188.0
    if pose:
        from grip_rig import build_grip, camera_hint
        build_grip(pose, render=True)
        hint = camera_hint(pose)
        target = Vector(hint["target"])
        z = Vector(hint["direction"]).normalized()
        x = Vector(hint["up"]).cross(z).normalized()
        basis = Matrix((x, z.cross(x), z)).transposed()
        span = hint["span"]
    else:
        ax, ay, az = map(math.radians, cfg["rotation"])
        root.matrix_world = (Matrix.Rotation(az, 4, 'Z') @ Matrix.Rotation(ax, 4, 'X')
                             @ Matrix.Rotation(ay, 4, 'Y'))
    distance = cfg.get("distance", 0)
    camera = Vector((0, 0, distance or 600))
    if "scale" in cfg:
        # 只渲染手机附近的方形透明层。裁切后仍以其中心对准机身原点。
        pixels = layer_pixels(cfg)
        span = pixels / cfg["scale"]
    scene.render.resolution_x = scene.render.resolution_y = pixels
    scene.render.resolution_percentage = 100
    cam = bpy.data.cameras.new("Product camera")
    cam.clip_end = 100000
    if distance:
        cam.type = "PERSP"
        cam.sensor_fit = "HORIZONTAL"
        if "principal" in cfg:
            # 相机保持原片光轴，移动取景窗到手机中心。仅平移图层会丢掉近远视差。
            dx, dy = frame_shift(cfg)
            camera.x, camera.y = -dx / cfg["scale"], -dy / cfg["scale"]
            cam.shift_x, cam.shift_y = dx / pixels, dy / pixels
            if cam.sensor_width * distance / span < 1:
                raise ValueError("焦距超出 Blender 范围，请检查 scale、distance 和 principal")
        cam.lens = cam.sensor_width * distance / span
    else:
        cam.type = "ORTHO"
        cam.ortho_scale = span
    scene.camera = bpy.data.objects.new("Camera", cam)
    scene.collection.objects.link(scene.camera)
    scene.camera.matrix_world = Matrix.Translation(
        target + basis @ camera) @ basis.to_4x4()

    def softbox(name, pos, power, width, height, color):
        data = bpy.data.lights.new(name, "AREA")
        data.energy, data.shape = power, "RECTANGLE"
        data.size, data.size_y, data.color = width, height, color
        light = bpy.data.objects.new(name, data)
        scene.collection.objects.link(light)
        light.location = target + basis @ Vector(pos)
        light.rotation_euler = (target - light.location).to_track_quat('-Z', 'Y').to_euler()

    softbox("Window", cfg.get("key", [-250, 300, 220]), 520_000, 175, 250, (1, .86, .73))
    softbox("Bounce", (260, -80, 230), 120_000, 145, 395, (.78, .88, 1))
    softbox("Edge", (0, 240, -195), 390_000, 295, 42, (.91, .96, 1))
    # 用明暗板模拟窗、衣服或周围景物的反射，仅影响镜面光路。
    for x, y, z, width, height, r, g, b in cfg.get("cards", []):
        bpy.ops.mesh.primitive_plane_add(size=1, location=(x,y,z))
        card = bpy.context.object
        card.name = "Reflection card"
        card.scale = (width, height, 1)
        card.rotation_euler = (-card.location).to_track_quat('Z', 'Y').to_euler()
        card.visible_camera = card.visible_shadow = card.visible_diffuse = False
        mat = bpy.data.materials.new("Reflection")
        mat.use_nodes = True
        tree = mat.node_tree
        bsdf = tree.nodes.get("Principled BSDF")
        tree.nodes.remove(bsdf)
        src = tree.nodes.new("ShaderNodeEmission")
        src.inputs[0].default_value = (r, g, b, 1)
        tree.links.new(src.outputs[0], tree.nodes.get("Material Output").inputs[0])
        mat.cycles.emission_sampling = 'NONE'
        card.data.materials.append(mat)
        card.hide_set(True)  # 保留离线渲染反射，避免打开工程时遮住机身。
    # 用数值毫米建模时默认工作区过近，打开文件先看到相机取景。
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = root
    for area in bpy.context.screen.areas if bpy.context.screen else ():
        if area.type == 'VIEW_3D':
            view = area.spaces.active
            view.region_3d.view_location = target
            view.region_3d.view_distance = span * 1.4
            view.region_3d.view_perspective = 'CAMERA'
            view.overlay.show_extras = False
            view.shading.color_type = 'MATERIAL'
    scene.render.filepath = "//phone.png"
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "phone.blend"), compress=True)
    bpy.ops.render.render(write_still=True)
    if size((out / "phone.png").read_bytes()) != (pixels, pixels):
        raise RuntimeError("渲染图层尺寸异常")
    save_json(out / "render.json", {"model_sha256": model_sha256,
              "body_mm": [phone_model.WIDTH, phone_model.HEIGHT, phone_model.THICKNESS],
              "blender": bpy.app.version_string, "samples": samples, "pose": pose,
              "camera_span_mm": span, "settings": cfg,
              "screen_sha256": digest(screen.read_bytes()) if screen else None})


def compose(out, cfg, photo, layer, chrome):
    # 输入全部内嵌，离线页面与自动导出使用同一个 Canvas，避免两套变换。
    def b64(data):
        return base64.b64encode(data).decode("ascii")

    payload = {"photo": b64(photo), "layer": b64(layer), "cfg": cfg}
    html = TEMPLATE.read_text(encoding="utf-8").replace(
        "/*PHOTO_DATA*/null", json.dumps(payload, ensure_ascii=True).replace("<", "\\u003c"))
    page = out / "studio.html"
    page.write_text(html, encoding="utf-8")
    save_json(out / "placement.json", cfg)
    if not chrome:
        print("已生成微调页，在浏览器中打开 studio.html 检查遮挡并导出 PNG。")
        return
    with tempfile.TemporaryDirectory() as profile:
        run = subprocess.run([chrome, "--headless", "--no-first-run", "--disable-extensions",
                              "--disable-sync", "--disable-background-networking",
                              "--user-data-dir=" + profile, "--virtual-time-budget=8000",
                              "--dump-dom", page.as_uri() + "#export"],
                             capture_output=True, timeout=90, check=True)
    encoded = run.stdout.partition(b"<body>data:image/png;base64,")[2].partition(b"<")[0]
    if not encoded:
        raise ValueError("合成失败，请打开 studio.html 查看错误并检查遮挡路径")
    data = base64.b64decode(encoded.strip(), validate=True)
    if size(data) != size(photo):
        raise ValueError("导出尺寸变化")
    (out / "composite.png").write_bytes(data)
    save_json(out / "check.json", {"original": digest(photo), "layer": digest(layer),
              "composite": digest(data), "size": size(data), "review": "待人工验收"})


def browser():
    mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if mac.is_file():
        return str(mac)
    return shutil.which("chromium") or shutil.which("google-chrome") or shutil.which("chrome")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    guide = sub.add_parser("reflections", help="只读估算反光板落点和已有板的前后顺序")
    guide.add_argument("photo", type=Path)
    guide.add_argument("config", type=Path)
    guide.add_argument("--radius", type=float, default=180, help="反光板中心离机身原点的距离，毫米")
    for mode in ("model", "grip", "fit", "compose"):
        cli = sub.add_parser(mode)
        cli.add_argument("--out", type=Path, required=True, help="新目录")
        if mode != "compose":
            cli.add_argument("--samples", type=int, default=96)
        if mode in ("model", "fit"):
            cli.add_argument("--screen", type=Path, help="竖屏界面 PNG")
        if mode == "model":
            cli.add_argument("--front", action="store_true")
        if mode == "grip":
            from grip_rig import POSES
            cli.add_argument("pose", choices=[*POSES, "all"])
        if mode in ("fit", "compose"):
            cli.add_argument("photo", type=Path)
            cli.add_argument("config", type=Path)
            cli.add_argument("--manual", action="store_true", help="只输出合成页，由浏览器手动导出")
        if mode == "compose":
            cli.add_argument("layer", type=Path, help="按同一相机导出的正方形透明 PNG")
    args = parser.parse_args()
    try:
        if args.command == "reflections":
            cfg = validate(json.loads(args.config.read_text(encoding="utf-8")), args.photo.read_bytes())
            print(json.dumps(reflections(cfg, args.radius), ensure_ascii=False, indent=2))
            return
        out = args.out.absolute()
        if not 1 <= getattr(args, "samples", 1) <= 1024:
            raise ValueError("samples 范围 1 到 1024")
        if getattr(args, "screen", None):
            w, h = size(args.screen.read_bytes())
            if w >= h:
                raise ValueError("界面应按机身竖向保存")
        if args.command in ("fit", "compose"):
            photo = args.photo.read_bytes()
            cfg = validate(json.loads(args.config.read_text(encoding="utf-8")), photo)
            if args.command == "compose":
                layer = reuse_layer(args.layer, cfg)
            elif args.screen and not screen_visible(cfg):
                raise ValueError("该机位看不到屏幕，请取消 --screen 或校准角度")
        create_dir(out)
        if args.command == "grip":
            for pose in (POSES if args.pose == "all" else [args.pose]):
                folder = out / pose if args.pose == "all" else out
                folder.mkdir(exist_ok=True)
                render(folder, {}, pose=pose, pixels=600, samples=args.samples)
        elif args.command == "model":
            render(out, {"rotation": [-10, 160 if args.front or args.screen else -13, -13]},
                   screen=args.screen, samples=args.samples)
        else:
            if args.command == "fit":
                render(out, cfg, screen=args.screen, samples=args.samples)
            else:
                (out / "phone.png").write_bytes(layer)
                if "principal" in cfg:
                    shutil.copyfile(args.layer.with_name("render.json"), out / "render.json")
            compose(out, cfg, photo, (out / "phone.png").read_bytes(),
                    None if args.manual else browser())
        print(f"输出 {out}")
    except ModuleNotFoundError as exc:
        parser.error(f"缺少 {exc.name}，请按 references/studio.md 配置独立 Python 环境")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
