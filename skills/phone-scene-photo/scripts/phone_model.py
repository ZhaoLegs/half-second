"""银色手机的参数化拍摄道具，供 Blender / bpy 使用。

单位统一为毫米数值，中心是裸机本体的包围盒中心。背面朝 +Z，机顶朝 +Y。
外廓和后摄位置均为摄影预演设定。倒角、凸起高度、接口与
材质是摄影用途的近似设计，未使用厂商 CAD。无商标，无内置界面。
"""
from math import cos, pi, sin
from pathlib import Path


WIDTH, HEIGHT, THICKNESS = 71.9, 150.0, 8.75
BODY_RADIUS = 13.0
LENSES = ((-21.6, 60.65), (-21.6, 41.4), (-3.45, 51.05))
# 从机身中心沿 +Z 标定，单位 mm。XY 采用正视图坐标，凸起高度为近似值。
PLATEAU_Z, RIM_Z, LENS_Z = 7.155, 9.046, 9.266
SENSOR_Z = 7.17


def build_phone(screen_path=None):
    """返回一个位于原点的 Empty。仅向当前集合添加物体，不修改摄影机与灯光。

    可传入竖版界面文件。正看屏幕时图像保持原方向，四角由屏幕网格裁切。
    """
    import bpy

    if screen_path:
        screen_path = Path(screen_path).expanduser().resolve(strict=True)
        if not screen_path.is_file():
            raise ValueError("屏幕贴图应为图片文件")
    data = bpy.data
    collection = bpy.context.collection
    root = data.objects.new("Phone • Silver", None)
    collection.objects.link(root)
    root.empty_display_size = 10
    root["body_mm"] = (WIDTH, HEIGHT, THICKNESS)
    root["view"] = "+Z rear, -Z screen, +Y top"

    def finish(name, rgb, metal, rough, coat=0, texture=None):
        # 颜色为线性反射值。仅界面使用贴图，镜头和金属均接受场景照明。
        m = data.materials.new(name)
        m.use_nodes = True
        m.diffuse_color = (*rgb, 1)
        tree = m.node_tree
        bsdf = tree.nodes.get("Principled BSDF")
        params = bsdf.inputs
        params["Base Color"].default_value = (*rgb, 1)
        params["Metallic"].default_value = metal
        params["Roughness"].default_value = rough
        params["Coat Weight"].default_value = coat
        params["Coat Roughness"].default_value = .105
        if texture:
            node = tree.nodes.new("ShaderNodeTexImage")
            node.image = data.images.load(str(texture), check_existing=False)
            node.image.pack()
            node.extension = "EXTEND"
            node.location = (-420, 0)
            tree.links.new(node.outputs["Color"], params["Emission Color"])
            params["Emission Strength"].default_value = 1
        return m

    alloy = finish("Anodized silver", (.65, .65, .655), .63, .305)
    polish = finish("Machined silver", (.77, .78, .81), .93, .18)
    inlay = finish("Frosted back", (.595, .60, .61), .32, .41, .12)
    antenna = finish("Antenna band", (.385, .385, .405), .18, .43)
    seam = finish("Fine seam", (.12, .125, .13), .44, .38)
    black = finish("Recess", (.002, .002, .003), .55, .36)
    glass = finish("Obsidian glass", (.002, .003, .005), .27, .13, .22)
    screen = finish("Display", (.005, .009, .014), .22, .18, .32, screen_path)
    lens = finish("Lens bezel", (.012, .012, .015), .62, .21)
    optic = finish("Coated optics", (.026, .018, .069), .82, .128, .12)
    iris = finish("Inner optics", (.010, .024, .062), .81, .092, .12)
    pearl = finish("Flash diffuser", (.94, .93, .89), .08, .32, .32)
    key_glass = finish("Control glass", (.15, .155, .17), .45, .22, .23)

    # 用物体空间毫米坐标采样，避免机身和镜台因包围盒不同而出现不同粒度。
    for mat, variation in ((alloy, .045), (inlay, .025)):
        tree = mat.node_tree
        rough = tree.nodes["Principled BSDF"].inputs["Roughness"]
        noise = tree.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 2.35
        noise.inputs["Detail"].default_value = 2
        tree.links.new(tree.nodes.new("ShaderNodeTexCoord").outputs["Object"], noise.inputs["Vector"])
        ramp = tree.nodes.new("ShaderNodeMapRange")
        ramp.inputs["To Min"].default_value = rough.default_value - variation
        ramp.inputs["To Max"].default_value = rough.default_value + variation
        tree.links.new(noise.outputs["Fac"], ramp.inputs["Value"])
        tree.links.new(ramp.outputs["Result"], rough)

    # 单层透明镀膜随角度反射场景灯和反光板，下方弧面产生随视点移动的高光。
    cover = data.materials.new("Anti-reflective cover")
    cover.use_nodes = True
    tree = cover.node_tree
    tree.nodes.remove(tree.nodes.get("Principled BSDF"))
    mix = tree.nodes.new("ShaderNodeMixShader")
    fresnel = tree.nodes.new("ShaderNodeFresnel")
    fresnel.inputs["IOR"].default_value = 1.26
    reflection = tree.nodes.new("ShaderNodeBsdfAnisotropic")
    reflection.inputs["Roughness"].default_value = .075
    reflection.inputs["Color"].default_value = (.76, .79, .91, 1)
    tree.links.new(fresnel.outputs[0], mix.inputs[0])
    tree.links.new(tree.nodes.new("ShaderNodeBsdfTransparent").outputs[0], mix.inputs[1])
    tree.links.new(reflection.outputs[0], mix.inputs[2])
    tree.links.new(mix.outputs[0], tree.nodes["Material Output"].inputs["Surface"])

    def mesh(name, verts, faces, mat, pos=(0, 0, 0), rot=(0, 0, 0), caps=0):
        geo = data.meshes.new(name)
        geo.from_pydata(verts, [], faces)
        geo.materials.append(mat)
        for i, poly in enumerate(geo.polygons):
            poly.use_smooth = i >= caps
        geo.update()
        obj = data.objects.new(name, geo)
        collection.objects.link(obj)
        obj.parent = root
        obj.location = pos
        obj.rotation_euler = rot
        return obj

    def contour(w, h, r):
        """逆时针圆角轮廓。圆形用整圈采样，胶囊形略过两条零长度边。"""
        if w == h == 2*r:
            return [(r*cos(i*pi/40), r*sin(i*pi/40)) for i in range(80)]
        ring = []
        for q, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
            skip = (w if q % 2 == 0 else h) == 2*r
            for i in range(21 - int(skip)):
                a = (20*q+i)*pi/40
                ring.append((sx*(w/2-r)+r*cos(a), sy*(h/2-r)+r*sin(a)))
        return ring

    def loft(name, mat, pos, levels, rot=(0, 0, 0)):
        # 各层的宽高与半径同步变化，避免缩放倒角造成法线失真。
        rings = [[(x, y, z) for x, y in contour(w, h, r)] for z, w, h, r in levels]
        n = len(rings[0])
        if not all(len(ring) == n for ring in rings):
            raise ValueError(f"{name} 的轮廓拓扑不同")
        top = n*(len(rings)-1)
        faces = [tuple(reversed(range(n))), tuple(range(top, top+n))]
        for i in range(top):
            j = i+1 if i % n < n-1 else i+1-n
            faces.append((i, j, j+n, i+n))
        return mesh(name, [pt for ring in rings for pt in ring], faces, mat, pos, rot, 2)

    def slab(name, mat, pos, w, h, r, depth, fillet=0, rot=(0, 0, 0)):
        """带倒角的面板。pos 位于底面中央，沿局部 +Z 向外凸出。"""
        layers = [(0, 0), (depth, 0)]
        if fillet:
            layers = [(0, 0), (depth-fillet, 0)]
            for i in range(1, 7):
                a = i*pi/12
                layers.append((depth+fillet*(sin(a)-1), fillet*(1-cos(a))))
        return loft(name, mat, pos, [(z, w-2*d, h-2*d, r-d) for z, d in layers], rot)

    def disk(name, mat, pos, radius, depth, fillet=0, rot=(0, 0, 0)):
        return slab(name, mat, pos, 2*radius, 2*radius, radius, depth, fillet, rot)

    def ring(name, mat, x, y, section):
        # 将逆时针截面绕光轴扫一周，斜看时可见镜圈内壁遮住一部分光学层。
        vertices = [(r*cos(i*pi/40), r*sin(i*pi/40), z) for r, z in section for i in range(80)]
        faces = []
        for i in range(len(vertices)):
            j = i+1 if i % 80 < 79 else i-79
            faces.append((i, j, (j+80) % len(vertices), (i+80) % len(vertices)))
        return mesh(name, vertices, faces, mat, (x,y,0))

    # 中框的后缘用较宽的圆弧捕捉环境反光，前缘过渡至玻璃压边。
    # 面板高出框体 0.052，外面正好位于 +THICKNESS/2。
    deck = THICKNESS/2-.052
    profile = [(-3.87, 1.12), (-3.79, .75), (-3.58, .41), (-3.32, .18),
               (-3.04, .04), (-2.78, 0), (deck-2.4, 0)]
    for i in range(1, 13):
        a = i*pi/24
        profile.append((deck-2.4+2.4*sin(a), 2.4*(1-cos(a))))
    loft("Chassis", alloy, (0, 0, 0), [(z, WIDTH-2*d, HEIGHT-2*d, BODY_RADIUS-d)
                                      for z, d in profile])
    for side in (-1, 1):
        for y in (-58.9, 58.9):
            track = profile+[(deck, 3.8)]
            verts = [(side*(WIDTH/2-d+.013), y+u, z+.012)
                     for z, d in track for u in (-.74, .74)]
            faces = [(i, i+1, i+3, i+2) for i in range(0, len(verts)-2, 2)]
            mesh("Antenna", verts, faces if side > 0 else [f[::-1] for f in faces], antenna)
    slab("Back seam", antenna, (0, -22.45, deck-.015), 64.15, 97.55, 9.75, .038)
    slab("Frosted panel", inlay, (0, -22.45, deck+.002), 63.94, 97.34, 9.65, .05, .04)

    # 按机背正视图摆放横向平台和光轴。
    loft("Camera plateau", alloy, (0, 51.0, 0), [
        (deck-.025, 67.2, 43.38, 12.55), (4.46, 66.5, 42.68, 12.2),
        (4.70, 65.28, 41.46, 11.59), (5.10, 63.93, 40.11, 10.92),
        (5.69, 62.79, 38.97, 10.35), (6.37, 62.04, 38.22, 9.97),
        (6.85, 61.74, 37.92, 9.82), (7.106, 61.66, 37.84, 9.78),
        (PLATEAU_Z, 61.54, 37.72, 9.72)])
    for i, (x, y) in enumerate(LENSES):
        disk("Barrel base", seam, (x,y,PLATEAU_Z-.04), 8.32, .21, .08)
        disk("Barrel", alloy, (x,y,7.25), 8.28, .27, .09)
        ring("Rim", polish, x,y, [
            (7.12,7.32),(8.24,7.32),(8.28,7.39),(8.28,8.47),
            (8.26,8.70),(8.14,8.91),(7.99,9.01),(7.80,RIM_Z),
            (7.35,RIM_Z),(7.20,8.99),(7.12,8.90)])
        ring("Optical seal", black, x,y, [
            (6.39,7.43),(7.25,7.43),(7.25,9.02),(7.11,9.18),
            (6.55,LENS_Z),(6.39,LENS_Z)])
        disk("Lens bezel", lens, (x,y,7.46), 6.48, .30, .10)
        disk("Lens window", glass, (x,y,7.70), 5.77, .15, .09)
        mesh("Cover", [(u,v,LENS_Z) for u,v in contour(12.8,12.8,6.4)],
             [tuple(range(80))], cover, (x,y,0), caps=1)
        radius = (2.30, 3.27, 4.08)[i]
        disk("Lens coating", optic, (x,y,7.81), radius, .21, .13)
        disk("Aperture", iris, (x,y,7.98), radius*.88, .16, .13)
        pupil = radius*(.54, .65, .81)[i]
        dome = []
        for j in range(10):
            r = pupil*(1-.11*j)
            z = 8.11 + .30*pupil*(1-(r/pupil)**2)
            dome.append((z, 2*r, 2*r, r))
        loft("Pupil", iris, (x,y,0), dome)
    for y, r, mat in ((61.16,3.34,pearl), (51.05,.37,black), (40.83,3.35,lens)):
        disk("Sensor rim", polish, (22.12,y,SENSOR_Z-.11), r+.12, .105, .05)
        disk("Sensor", mat, (22.12,y,SENSOR_Z-.10), r, .10, .075)
    disk("Flash center", pearl, (22.12,61.16,SENSOR_Z-.06), 1.24, .13, .11)
    for r in (1.55,2.05,2.55):
        ring("Flash diffuser ridge", pearl, 22.12,61.16,
             [(r-.10,7.16),(r+.10,7.16),(r+.02,7.21),(r-.02,7.21)])

    # 机背视图左为电源键，右为操作键、音量键。
    for side, y, length in ((-1,19.47,17.71), (1,40.71,6.92), (1,26.56,11.21), (1,12.37,11.21)):
        rot = (0, side*pi/2, 0)
        slab("Button gasket", seam, (side*35.93,y,0), 2.98, length+.3, 1.48, .085, .06, rot)
        slab("Side button", alloy, (side*35.99,y,0), 2.66, length, 1.33, .35, .24, rot)
    slab("Control seal", seam, (-35.93,-23.39,0), 3.04, 17.11, 1.52, .06, .04, (0,-pi/2,0))
    slab("Camera control", key_glass, (-35.96,-23.39,0), 2.59, 16.65, 1.295, .05, .04, (0,-pi/2,0))
    down = (pi/2, 0, 0)
    slab("USB trim", polish, (0,-74.98,-.33), 9.5, 3.7, 1.8, .09, .05, down)
    slab("USB recess", black, (0,-75.04,-.33), 8.9, 3.1, 1.55, .09, .04, down)
    slab("USB tongue", seam, (0,-75.1,-.33), 6.64, .64, .3, .06, .04, down)
    for side in (-1, 1):
        disk("Fastener", seam, (side*6.86,-74.98,-.33), .70, .06, .03, down)
        for i in range(6):
            disk("Grille", black, (side*(10.5+i*2.2),-74.98,-.33), .675, .07, .055, down)

    front = (0, pi, 0)
    slab("Front edge", glass, (0,0,-3.80), 70.2, 148.3, 12.4, .53, .45, front)
    sw, sh = 66.8, 144.9
    panel = slab("Screen", screen, (0,0,-4.30), sw, sh, 10.8, .06, .035, front)
    uv = panel.data.uv_layers.new(name="Screen UV")
    for loop in panel.data.loops:
        x, y, _ = panel.data.vertices[loop.vertex_index].co
        uv.data[loop.index].uv = (x/sw+.5, y/sh+.5)
    slab("Front island", black, (0,67.05,-4.35), 15.68, 6.08, 3.04, .024, .01, front)
    disk("Front camera", iris, (-4.73,67.05,-4.37), 1.36, .005, .003, front)
    slab("Earpiece", black, (0,73.38,-4.31), 22, .43, .21, .036, .018, front)
    return root
