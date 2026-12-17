"""六种手机动作的可编辑三维骨架，仅供姿势参考。

裸机为 71.9 × 150 × 8.75 mm，+Z 机背，-Z 屏幕，+Y 机顶。每手 21 点，
以腕点为父级，拇指依次为 CMC、MCP、IP、指腹，其余为 MCP、PIP、DIP、
指腹。点位是摄影摆位近似，不是手部扫描或自动拟合结果。仅建模持机手。
"""

POSES = {
    "read": "右手竖握读屏",
    "landscape": "双手横拍，右拇指按快门",
    "call": "左手贴左耳接听",
    "voice": "右手托举发语音",
    "shutter": "右手竖拍，拇指按快门",
    "share": "左手持机，两人共看",
}

# 局部 u 朝持机人右侧，v 向上，w 指向机背。下列数值为指腹中心到机心的距离。
TIP_RADIUS = 6.5
THUMB_RADIUS = 7.5
SIDE = 71.9 / 2 + TIP_RADIUS
END = 150 / 2 + TIP_RADIUS
BACK = 8.75 / 2 + TIP_RADIUS
SCREEN = -8.75 / 2 - THUMB_RADIUS


def camera_hint(pose):
    """返回相机所在方向、画面上方、瞄准点、正交方形取景跨度，单位 mm。"""
    direction, up, target, span = {
        "read": ((-.28, .12, -1), (0, 1, 0), (0, -8, 0), 224),
        "landscape": ((0, .14, 1), (-1, 0, 0), (7, 0, 0), 320),
        "call": ((.32, -.12, 1), (0, 1, 0), (0, -8, 0), 224),
        "voice": ((1, 0, -.16), (0, 0, -1), (0, 0, 30), 210),
        "shutter": ((-.14, .09, -1), (0, 1, 0), (0, -8, 0), 224),
        "share": ((.22, .08, -1), (0, 1, 0), (0, -8, 0), 224),
    }[pose]
    return dict(direction=direction, up=up, target=target, span=span)


def _hand(side, wrist, fingers, landscape=False):
    def world(p):
        u, v, w = p
        if side == "left":
            u = -u
        return (-v, -u, w) if landscape else (-u, v, w)

    return dict(side=side, wrist=world(wrist),
                fingers={name: tuple(map(world, chain)) for name, chain in fingers.items()})


def _portrait(pose):
    # 从机背绕到远侧框，小指在底边独立承重。接听时拇指让出整块玻璃。
    fingers = {
        "thumb": ((54, -52, 6), (50, -25, -8), (40, -7, -16), (24, 2, SCREEN)),
        "index": ((21, -4, 21), (-13, 5, 17), (-36, 6, 14), (-SIDE, 2, 0)),
        "middle": ((16, -22, 22), (-16, -13, 16), (-36, -10, 14), (-SIDE, -12, 1)),
        "ring": ((20, -40, 20), (-13, -33, 17), (-36, -31, 14), (-SIDE, -34, 1)),
        "little": ((24, -56, 18), (6, -75, 17), (-3, -83, 12), (-15, -END, 2.5)),
    }
    if pose == "shutter":
        fingers["thumb"] = ((54, -56, 5), (43, -46, -15), (21, -46, -20), (0, -50, SCREEN))
    elif pose == "share":
        fingers["thumb"] = ((55, -54, 8), (51, -30, -8), (45, -11, -15), (30, 0, SCREEN))
        fingers["index"] = ((21, -4, 21), (-12, 9, 17), (-35, 9, 15), (-SIDE, 6, 1))
    elif pose == "call":
        fingers["thumb"] = ((56, -53, 10), (55, -31, 2), (51, -14, 0), (SIDE + 1, 3, 0))
        fingers["index"] = ((16, 0, 24), (-16, 9, 20), (-36, 10, 15), (-SIDE, 6, 1))
        fingers["middle"] = ((17, -18, 22), (-16, -8, 16), (-35, -7, 14), (-SIDE, -9, 1))
        fingers["ring"] = ((21, -37, 20), (-10, -30, 19), (-36, -28, 15), (-SIDE, -29, 2))
    side = "left" if pose in ("call", "share") else "right"
    return _hand(side, (60, -86, 20), fingers)


def _horizontal(side):
    # 机顶在持机人的左手旁。左侧三指只扣短边，避开凸出的镜头平台。
    fingers = {
        "thumb": ((99, -32, -10), (87, -12, -22), (69, -4, -21), (51, -1, SCREEN)),
        "index": ((111, 11, 7), (89, 39, 7), (68, 46, 5), (53, SIDE, 0)),
        "middle": ((103, -6, 14), (75, 10, 26), (54, 14, 20), (39, 13, BACK)),
        "ring": ((96, -23, 16), (74, -8, 25), (58, -6, 20), (43, -6, BACK)),
        "little": ((91, -40, 15), (79, -25, 24), (70, -22, 17), (57, -23, BACK)),
    }
    if side == "left":
        fingers["thumb"] = ((99, -32, -10), (92, -9, -20), (78, 5, -19), (61, 8, SCREEN))
        for name, x, y in (("middle", 103, 10), ("ring", 96, -7), ("little", 91, -22)):
            fingers[name] = ((x, y-16, 14), (90, y+2, 31), (85, y+4, 15), (END, y, 0))
    return _hand(side, (130, -61, 5), fingers, landscape=True)


def _voice():
    # 屏幕朝上。四个指腹从下方抵住机背，拇指稳住近侧长边，底端朝嘴。
    fingers = {"thumb": ((48, -39, 43), (56, -21, 23), (54, -6, 9), (SIDE+1, 7, 0))}
    for name, x, y, reach in (("index", 24, 22, 27), ("middle", 24, 4, 31),
                              ("ring", 24, -15, 28), ("little", 26, -33, 20)):
        fingers[name] = ((x, y-13, 38), (x-reach, y-4, 28),
                         (x-reach-11, y, 16), (x-reach-24, y, BACK))
    return _hand("right", (46, -57, 70), fingers)


def grip_data(pose):
    """获取与 Blender 解耦的毫米坐标，每次返回独立数据。"""
    if pose not in POSES:
        raise ValueError(f"未知握姿 {pose!r}，可选 {', '.join(POSES)}")
    if pose == "landscape":
        return _horizontal("left"), _horizontal("right")
    if pose == "voice":
        return (_voice(),)
    return (_portrait(pose),)


def build_grip(pose, *, render=False):
    """返回骨架 Empty。旋转各关节即可调节下游骨节。仅独立动作预览传 render=True。"""
    hands = grip_data(pose)
    import bpy
    import bmesh
    from mathutils import Vector

    def material(name, color):
        mat = bpy.data.materials.new("Guide • " + name)
        mat.diffuse_color = (*color, 1)
        mat.use_nodes = True
        mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*color, 1)
        return mat

    bone = material("Bone", (.03, .36, .44))
    joint = material("Joint", (.64, .88, .93))
    pad = material("Contact", (1.0, .32, .06))
    meshes = {}

    def obj(name, parent=None, offset=(0, 0, 0), mesh=None):
        item = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(item)
        item.parent = parent
        item.location = offset
        item.hide_render = not render
        return item

    def shape(mat, radius, length=None):
        key = (mat.name, radius, length)
        if key not in meshes:
            bm = bmesh.new()
            if length is None:
                bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=16, radius=radius)
            else:
                bmesh.ops.create_cone(bm, segments=20, radius1=radius, radius2=radius*.86,
                                      depth=length, cap_ends=True)
            geo = bpy.data.meshes.new(mat.name)
            for face in bm.faces:
                face.smooth = True
            bm.to_mesh(geo)
            bm.free()
            geo.materials.append(mat)
            meshes[key] = geo
        return meshes[key]

    root = obj("Grip • " + POSES[pose])
    root.empty_display_size = 3
    root["pose"] = pose
    root["guide_only"] = True
    for hand in hands:
        prefix = hand["side"] + "."
        wrist = obj(prefix+"wrist", root, hand["wrist"], shape(joint, 9))
        for finger, points in hand["fingers"].items():
            thumb = finger == "thumb"
            names = ("CMC", "MCP", "IP", "pad") if thumb else ("MCP", "PIP", "DIP", "pad")
            parent, start = wrist, Vector(hand["wrist"])
            for index, (label, point) in enumerate(zip(names, points)):
                delta = Vector(point) - start
                name = prefix + finger + "." + label
                rod = obj(name+".shaft", parent, delta/2, shape(bone, 3.6, delta.length))
                rod.rotation_mode = "QUATERNION"
                rod.rotation_quaternion = delta.to_track_quat("Z", "Y")
                radius = (6, 5, 4.5, THUMB_RADIUS if thumb else TIP_RADIUS)[index]
                parent = obj(name, parent, delta, shape(pad if index == 3 else joint, radius))
                start = Vector(point)
    return root
