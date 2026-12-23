"""只读核对银色手机道具的画面比例。仅限原图或等比缩放图。"""

import argparse
from math import asin, degrees, dist, isfinite


# 裸机尺寸见 phone_model.py。正面长宽不能用于推算机身厚度。
TARGET = 150.0 / 71.9


def measure(coords, reference=None):
    if reference is not None and min(reference) <= 0:
        raise ValueError("参照的像素距离和已知实长都应大于零")
    points = list(zip(coords[::2], coords[1::2]))
    pairs = list(zip(points, points[1:] + points[:1]))
    sides = [dist(a, b) for a, b in pairs]
    if not all(d > 0 and isfinite(d) for d in sides):
        raise ValueError("四个角须互不重合，边长须为有限正数")

    # 沿轮廓测欧氏距离，消除画面内旋转的影响，不拟合或拉正透视。
    unit = [((b[0] - a[0]) / d, (b[1] - a[1]) / d) for (a, b), d in zip(pairs, sides)]
    turns, errors = [], []
    for (x, y), (u, v) in zip(unit, unit[1:] + unit[:1]):
        turns.append(x * v - y * u)
        errors.append(degrees(asin(min(1.0, abs(x * u + y * v)))))
    if not (min(turns) > 0 or max(turns) < 0):
        raise ValueError("请按顺时针或逆时针依次输入四角，避免共线、交叉或凹陷")

    opposite = list(zip(sides[:2], sides[2:]))
    short, long = sorted((a + b) / 2 for a, b in opposite)
    mismatch = max(abs(a - b) / ((a + b) / 2) for a, b in opposite)
    ratio = long / short
    if not all(map(isfinite, (short, long, ratio))):
        raise ValueError("像素值超出计算范围")
    lines = [
        "依次四边 (px)  " + "  ".join(f"{d:.2f}" for d in sides),
        f"长、短边均值  {long:.2f} × {short:.2f} px",
        f"消旋后长宽比  {ratio:.4f}  道具目标 {TARGET:.4f}  相对偏差 {ratio / TARGET - 1:+.2%}",
        f"最大对边差 {mismatch:.2%}  最大直角偏差 {max(errors):.2f}°",
        "仅供复核。透视可能缩短单轴，即使比例吻合也不能确认实物大小。",
    ]
    # 提醒重新检查取点，并非机型公差或成片验收标准。
    if max(errors) > 5 or mismatch > 0.05:
        lines.append("对边差超过 5% 或角偏差超过 5°，请检查透视与取点。暂不估算实长。")
    elif reference is not None:
        px, mm = reference
        height, width = long * (mm / px), short * (mm / px)
        if not all(d > 0 and isfinite(d) for d in (height, width)):
            raise ValueError("参照比例超出计算范围")
        lines.append(f"按共面参照估算  长 {height:.1f} mm  宽 {width:.1f} mm。短边假定与长边同尺度。")
    else:
        lines.append("无已知实长参照，不估算物理尺寸。")
    return "\n".join(lines)


def span(x1, y1, x2, y2, w, h):
    if w <= 0 or h <= 0 or max(x1, x2) > w or max(y1, y2) > h:
        raise ValueError("请给出正的画宽和画高，两端点须在画面内")
    distance = dist((x1, y1), (x2, y2))
    if distance == 0 or not isfinite(distance):
        raise ValueError("两个端点须有有限的正距离")
    return (f"端点距离 {distance:.2f} px  水平跨度占画宽 {abs(x2 - x1) / w:.2%}  "
            f"垂直跨度占画高 {abs(y2 - y1) / h:.2%}。画面占比不能确认实物尺寸。")


def compare_face(phone_px, face_px, face_mm, face_z, phone_z):
    """平行成像面的两条短线段。深度沿相机光轴，单位须相同。"""
    if not all(isfinite(v) and v > 0 for v in (phone_px,face_px,face_mm,face_z,phone_z)):
        raise ValueError("图面长度、参照实长与相机深度都须为有限正数")
    ratio = phone_px / face_px
    magnification = face_z / phone_z
    expected = 150 / face_mm * magnification
    if not all(isfinite(v) and v > 0 for v in (ratio,magnification,expected)):
        raise ValueError("比例超出计算范围")
    return (f"手机长轴 / 鼻根至下巴  {ratio:.3f}  深度放大倍数  {magnification:.3f}\n"
            f"两线段平行画幅时的估计比例  {expected:.3f}  对应手机长轴  {expected*face_px:.1f} px\n"
            "头部俯仰与机身转角会改变投影。不可凭人群均值直接缩放手机。")


def grip_projection(short_px, *, length=None, eye_chin=None, finger=None, spread=None,
                    gaps=None, reach=None, wrist=None, arm=None):
    """同一只手、同一张照片的人工取点。只报二维比值，不推算人体尺寸或作判定。"""
    if short_px <= 0 or (length is not None and length <= 0):
        raise ValueError("请沿手机自身长、短轴量像素，切勿用外接框")
    lines = []

    def ratio(label, numerator, denominator):
        value = numerator / denominator
        if not isfinite(value) or value <= 0:
            raise ValueError("距离与比例须为有限正数")
        lines.append(f"{label}  {value:.3f}")

    if eye_chin is not None:
        if eye_chin <= 0:
            raise ValueError("眼中点至下巴的投影距离须为正")
        if length is not None:
            ratio("机长 / 眼中点至下巴", length, eye_chin)
        ratio("机宽 / 眼中点至下巴", short_px, eye_chin)
    for name, value in (("指宽", finger), ("腕宽", wrist), ("握指含缝跨度", spread)):
        if value is not None:
            ratio(name + " / 机宽", value, short_px)
    if gaps is not None:
        if spread is None or not 0 <= gaps < spread:
            raise ValueError("指缝合计须小于同一截线上实测的含缝跨度")
        ratio("扣除指缝后的覆盖 / 机宽", spread - gaps, short_px)
    if reach is not None:
        if length is None or reach > length:
            raise ValueError("横握须提供 --length 并沿长轴从同端边缘量至机背内的指尖")
        ratio("横握伸入 / 机长", reach, length)
    if arm is not None:
        upper, fore = arm
        if upper <= 0:
            raise ValueError("肩到肘的投影距离须为正")
        ratio("肘腕 / 肩肘", fore, upper)
    if not lines:
        raise ValueError("至少给一项同图实测值，遮挡处不要猜")
    lines.append("仅为投影，须对照持机人的姿势、机位和前后距离。侧转、前伸或遮挡时勿据此单独缩手或手机。")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--corners", nargs=8, type=float, metavar=("X1", "Y1", "X2", "Y2", "X3", "Y3", "X4", "Y4"),
                      help="机面须近似平行成像面。沿完整外框依次给出四角像素坐标，圆角取相邻直边延长线交点")
    mode.add_argument("--span", nargs=6, type=float, metavar=("X1", "Y1", "X2", "Y2", "W", "H"),
                      help="两端点坐标与画面宽高，单位均为像素。只测画面占比")
    mode.add_argument("--face", nargs=5, type=float,
                      metavar=("PHONE_PX","FACE_PX","FACE_MM","FACE_Z","PHONE_Z"),
                      help="手机长轴像素、鼻根到下巴像素和毫米数、脸与手机各自的相机深度。仅供预演")
    parser.add_argument("--reference", nargs=2, type=float, metavar=("PX", "MM"),
                        help="限四角模式。须确认参照线在同图近旁、共面且与机身长边平行。给出像素距离和已知毫米数，勿猜掌宽")
    mode.add_argument("--grip", nargs=1, type=float, metavar="WIDTH",
                      help="机身自身短轴投影像素。以下可选值均在同图同一持机者身上量，按可见部分填写")
    group = parser.add_argument_group("握姿与人物投影，仅配合 --grip")
    for key, label in (("length", "机身长轴投影"), ("eye-chin", "双眼中心连线中点至下巴"), ("finger", "垂直指轴的单指宽"),
                       ("spread", "同一截线上数指含缝跨度"), ("gaps", "同一截线指缝合计"),
                       ("reach", "横握时指尖从短边向机背内伸入量"), ("wrist", "垂直前臂的腕宽")):
        group.add_argument("--" + key, nargs=1, type=float, metavar="PX", help=label)
    group.add_argument("--arm", nargs=2, type=float, metavar=("UPPER", "FORE"), help="同侧肩肘、肘腕距离")
    args = parser.parse_args()
    if not all(isfinite(n) and n >= 0 for group in vars(args).values() if group for n in group):
        parser.error("请输入非负有限数")
    if args.reference and not args.corners:
        parser.error("参照只用于四角模式")
    grip = {k: v[0] if len(v) == 1 else v for k, v in vars(args).items()
            if k in ("length", "eye_chin", "finger", "spread", "gaps", "reach", "wrist", "arm") and v is not None}
    if grip and not args.grip:
        parser.error("握姿参数须与 --grip 一起使用")
    try:
        if args.grip:
            print(grip_projection(*args.grip, **grip))
        elif args.face:
            print(compare_face(*args.face))
        else:
            print(span(*args.span) if args.span else measure(args.corners, args.reference))
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
