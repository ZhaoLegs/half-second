# /// script
# requires-python = ">=3.11,<3.12"
# dependencies = ["mediapipe==0.10.35", "numpy==2.3.5", "pillow==13.0.0"]
# ///
"""在本地测量照片上的二维肩肘腕与眼部位置，原图仅供读取。"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.request import urlopen

CACHE_ROOT = (Path.home() / "Library/Caches" if sys.platform == "darwin" else
              Path(os.getenv("XDG_CACHE_HOME", Path.home() / ".cache")).expanduser())
MAX_CANDIDATES = 4
MODEL_INFO = {
    "pose": {
        "url": "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task",
        "sha256": "5134a3aad27a58b93da0088d431f366da362b44e3ccfbe3462b3827a839011b1",
    },
    "face": {
        "url": "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
        "sha256": "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff",
    }
}
ARM = {"left_shoulder": 11, "left_elbow": 13, "left_wrist": 15,
       "right_shoulder": 12, "right_elbow": 14, "right_wrist": 16}
FACE = {"nose_root": 168, "nose_tip": 1, "chin": 152, "upper_lip": 13, "lower_lip": 14,
        "right_outer": 33, "right_inner": 133, "right_iris": 468,
        "left_outer": 263, "left_inner": 362, "left_iris": 473}


def default_models(root):
    """优先使用新目录，升级时复用旧版已有的模型缓存。"""
    current = root / "half-second/mediapipe"
    legacy = root / "phone-scene-photo/mediapipe"
    if not current.exists() and any((legacy / f"{key}.task").is_file() for key in MODEL_INFO):
        return legacy
    return current


DEFAULT_MODELS = default_models(CACHE_ROOT)


def sha(path, algorithm="sha256"):
    with path.open("rb") as f:
        digest = hashlib.new(algorithm)
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
        return digest.hexdigest()


def prepare(folder):
    """只下载两份固定来源的模型，校验通过后才移到缓存。"""
    folder.mkdir(parents=True, exist_ok=True)
    for name, info in MODEL_INFO.items():
        path = folder / (name + ".task")
        if not path.exists() or sha(path) != info["sha256"]:
            with tempfile.TemporaryDirectory(dir=folder) as temp:
                partial = Path(temp) / path.name
                with urlopen(info["url"], timeout=45) as response:
                    partial.write_bytes(response.read(16 * 1024 * 1024))
                if sha(partial) != info["sha256"]:
                    raise ValueError(f"模型下载校验失败，已保留原缓存 {path}")
                partial.replace(path)
        print(f"校验通过 {path}", file=sys.stderr)


def model(folder, name):
    path = folder / (name + ".task")
    if not path.is_file():
        raise ValueError(f"缺少 {path}，请先运行 --prepare")
    if sha(path) != MODEL_INFO[name]["sha256"]:
        raise ValueError(f"模型文件与记录中的版本不符 {path}")
    from mediapipe.tasks.python import BaseOptions
    return BaseOptions(model_asset_path=str(path))


def detect(array, pad, pose, face):
    import mediapipe as mp
    import numpy as np

    height, width = array.shape[:2]
    # 不裁去一像素原画面。只在内存中改变周围空间，输出统一减去留边。
    data = np.pad(array, ((pad, pad), (pad, pad), (0, 0)), constant_values=124) if pad else array
    im = mp.Image(image_format=mp.ImageFormat.SRGB, data=data)
    pose_result = pose.detect(im).pose_landmarks
    face_result = face.detect(im).face_landmarks

    def point(item):
        x, y = item.x*im.width - pad, item.y*im.height - pad
        return {"xy": [round(x, 2), round(y, 2)], "inside": 0 <= x < width and 0 <= y < height}

    joints, features, offsets = {}, {}, {}
    if pose_result:
        for name, i in ARM.items():
            joint = pose_result[0][i]
            joints[name] = dict(point(joint), visibility=round(joint.visibility, 4))
    if face_result:
        features = {name: point(face_result[0][i]) for name, i in FACE.items()}
        for side in ("left", "right"):
            # 先将眼角按画面从左至右排序，消除人物左右眼方向相反的影响。
            a, b = sorted(features[side + suffix]["xy"] for suffix in ("_inner", "_outer"))
            x, y = features[side + "_iris"]["xy"]
            span = math.dist(a, b)
            if span > 1:
                dx, dy = (b[0]-a[0])/span, (b[1]-a[1])/span
                offsets[side] = {
                    "width_px": round(span, 2),
                    "along": round(((x-a[0])*dx + (y-a[1])*dy)/span, 4),
                    "normal": round((-(x-a[0])*dy + (y-a[1])*dx)/span, 4)}
    return {"pad_px": pad, "pose_count": len(pose_result), "face_count": len(face_result),
            "pose": joints, "face": features, "eye_offsets": offsets}


def assess(samples, width, multi):
    # 这些阈值只用于列出需复核的位置。即便复测稳定，仍可出现遮挡误认。
    scores = {}
    for section in ("pose", "face"):
        for name, point in samples[0][section].items():
            checks = [s[section][name] for s in samples[1:] if name in s[section]]
            drift = max((math.dist(point["xy"], p["xy"]) for p in checks), default=None)
            reasons = []
            if multi:
                reasons.append("多人风险，需确认同一人物")
            if not point["inside"]:
                reasons.append("画外")
            if point.get("visibility", 1) < .75:
                reasons.append("可见度低")
            if len(checks) < len(samples) - 1:
                reasons.append("复测未检全")
            if drift is not None and drift > width * (.06 if section == "pose" else .015):
                reasons.append("位置不稳定")
            scores[name] = {"n_repeat": len(checks),
                            "max_shift_px": round(drift, 2) if drift is not None else None,
                            "review": reasons}
    return scores


def image_id(path):
    for name in (path.name, path.parent.name):
        match = re.match(r"^([A-Za-z]+\d+)(?:[-_.]|$)", name)
        if match:
            return match.group(1)
    return path.stem


def measure(path, pose, face, review_multi):
    import numpy as np
    from PIL import Image

    with Image.open(path) as im:
        array = np.asarray(im.convert("RGB"))
    height, width = array.shape[:2]
    samples = [detect(array, round(width*p/1536), pose, face) for p in (0, 200, 450)]
    warnings = []
    manual = image_id(path) in review_multi
    multiple = any(s["pose_count"] > 1 or s["face_count"] > 1 for s in samples)
    if manual:
        warnings.append("人工标注需检查多人、他人局部或倒影，核对手臂归属和视线。")
    if multiple:
        warnings.append("存在多个候选，身体与脸分别取首个结果，可能来自不同人物。留边后主角也可能改变。")
    for key, label in (("pose", "肩肘腕"), ("face", "脸部")):
        if not samples[0][key]:
            warnings.append("原片未检出" + label)
        elif any(not s[key] for s in samples[1:]):
            warnings.append(label + "留边复测未检全")
    return {"id": image_id(path), "source": path.name,
            "multi_person": {"manual_review": manual, "multiple_candidates": multiple},
            "sha256": sha(path), "sha1": sha(path, "sha1"),
            "size": [width, height], "warnings": warnings,
            "original": samples[0], "stability": assess(samples, width, manual or multiple),
            "padded_checks": samples[1:]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, default=DEFAULT_MODELS,
                        help=f"模型缓存目录，默认 {DEFAULT_MODELS}")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare", action="store_true", help="仅校验或下载官方模型，不读取照片")
    mode.add_argument("--batch", type=Path, default=Path.cwd(), help="读取 A*-*.png，默认当前目录")
    mode.add_argument("--sources", type=Path, nargs="+", help="指定本地照片列表")
    parser.add_argument("--review-multi", nargs="+", default=[], metavar="ID",
                        help="人工标记需要核对人物归属的照片编号，例如 A1 A2")
    parser.add_argument("--output", type=Path, help="新建 JSON，不覆盖旧记录。不指定时输出到终端")
    args = parser.parse_args()
    if args.prepare:
        if args.output or args.review_multi:
            parser.error("--prepare 不生成检测记录，也不读取人工标记")
        try:
            prepare(args.models)
        except (OSError, ValueError) as error:
            parser.error(str(error))
        return
    files = args.sources or sorted(args.batch.glob("A*-*.png"))
    if not files:
        parser.error("未找到原片")
    if args.output and args.output.exists():
        parser.error("输出已存在，请选新路径")
    for path in files:
        if not path.is_file():
            parser.error(f"找不到原片 {path}")
    unknown = set(args.review_multi) - {image_id(p) for p in files}
    if unknown:
        parser.error(f"待复核编号未找到 {sorted(unknown)}")
    try:
        import mediapipe as mp
        from mediapipe.tasks.python import vision
    except ImportError as error:
        parser.error(f"请用 uv run --python 3.11 运行检测脚本，或安装文件头所列依赖。{error}")
    try:
        pose_opts = vision.PoseLandmarkerOptions(base_options=model(args.models, "pose"),
                                                 num_poses=MAX_CANDIDATES)
        face_opts = vision.FaceLandmarkerOptions(base_options=model(args.models, "face"),
                                                 num_faces=MAX_CANDIDATES)
    except ValueError as error:
        parser.error(str(error))
    with (vision.PoseLandmarker.create_from_options(pose_opts) as pose,
          vision.FaceLandmarker.create_from_options(face_opts) as face):
        result = {
            "max_candidates": MAX_CANDIDATES, "mediapipe": mp.__version__,
            "models": MODEL_INFO, "pose_ids": ARM, "face_ids": FACE,
            "notes": ("单图检测各保留首个身体与脸部候选，无法确定人物归属，未检出多人也不能排除多人。"
                      "原图左上角原点，横向右、纵向下，单位像素，左右按人物。"
                      "虹膜在眼角连线的投影用 0 至 1 表示画面左至右的相对位置，不能据此定位视线目标。"),
            "images": [measure(file, pose, face, args.review_multi) for file in files],
        }
    text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as f:
            print(text, file=f)
    else:
        print(text)


if __name__ == "__main__":
    main()
