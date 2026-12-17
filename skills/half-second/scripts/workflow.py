#!/usr/bin/env python3
"""在当前工作项目目录查看各批次的状态。默认只读。--write 只写 提示词/工作流.json。"""

import argparse
import json
from datetime import datetime
from pathlib import Path

ROOT = Path.cwd()
LIBRARY = ROOT / "提示词"
INDEX = LIBRARY / "工作流.json"
CATALOG = LIBRARY / "镜头库.json"

STAGES = ("写词", "已出图", "已评片", "已对照", "已选片")


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def shot_list(path):
    if not path.is_file():
        return []
    data = load_json(path)
    return data if isinstance(data, list) else []


def image_exists(folder, shot):
    name = shot.get("image")
    if isinstance(name, str) and name and (folder / name).is_file():
        return True
    shot_id = shot.get("id")
    title = shot.get("title")
    if isinstance(shot_id, str) and isinstance(title, str):
        for ext in (".png", ".jpg", ".jpeg", ".webp"):
            if (folder / f"{shot_id}-{title}{ext}").is_file():
                return True
    return False


def previous_name(folder_name, names):
    if folder_name.endswith("重拍"):
        base = folder_name[: -len("重拍")]
        if base in names:
            return base
    if "-v" in folder_name:
        stem, _, ver = folder_name.rpartition("-v")
        if ver.isdigit() and int(ver) > 1:
            prev = f"{stem}-v{int(ver) - 1}"
            if prev in names:
                return prev
            if int(ver) == 2 and stem in names:
                return stem
    return None


def inspect(folder, names, catalog):
    record_path = folder / "批次.json"
    shots = shot_list(folder / "镜头.json")
    has_prompt = bool(shots) and all(isinstance(s, dict) and s.get("prompt") for s in shots)
    generated = bool(shots) and all(isinstance(s, dict) and image_exists(folder, s) for s in shots)
    sketched = bool(shots) and any(isinstance(s, dict) and s.get("sketch_image") for s in shots)
    reviewed = (folder / "评片.json").is_file()
    compared = (folder / "对照.json").is_file()
    picked = any(isinstance(s, dict) and s.get("pick") for s in shots)

    if picked:
        stage = "已选片"
    elif compared:
        stage = "已对照"
    elif reviewed:
        stage = "已评片"
    elif generated:
        stage = "已出图"
    elif has_prompt:
        stage = "写词"
    else:
        stage = "写词"

    recorded = None
    if record_path.is_file():
        recorded = load_json(record_path)

    rel = folder.relative_to(LIBRARY).as_posix() + "/镜头.json"
    # 导出页面不会改变批次的更新时间。
    records = {"镜头.json", "批次.json", "评片.json", "对照.json"}
    mtimes = [p.stat().st_mtime for p in folder.iterdir()
              if (p.name in records or p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"})
              and p.is_file()]
    updated = datetime.fromtimestamp(max(mtimes)).isoformat(timespec="seconds") if mtimes else None

    item = {
        "batch": folder.name,
        "stage": stage,
        "version": 2 if folder.name.endswith("重拍") or folder.name.endswith("-v2") else 1,
        "previous": previous_name(folder.name, names),
        "count": len(shots),
        "has_prompts": has_prompt,
        "has_images": generated,
        "has_sketch": sketched,
        "reviewed": reviewed,
        "compared": compared,
        "picked": picked,
        "in_catalog": rel in catalog,
        "source": "inferred",
        "updated": updated,
    }
    if isinstance(recorded, dict):
        item["source"] = "批次.json"
        for key in ("stage", "mode", "version", "previous", "count", "ratio"):
            if key in recorded:
                item[key] = recorded[key]
        if recorded.get("stage") in STAGES:
            item["recorded_stage"] = recorded["stage"]
            item["stage_matches_files"] = recorded["stage"] == stage
    if (folder / "验收.json").is_file():
        from quality import assess
        try:
            _, item["quality"] = assess(folder)
        except (OSError, ValueError, TypeError) as error:
            item["quality_error"] = str(error)
    return item


def collect():
    entries = LIBRARY.iterdir() if LIBRARY.exists() else ()
    folders = sorted(
        [p for p in entries if p.is_dir() and (p / "镜头.json").is_file()],
        key=lambda p: p.name,
    )
    names = {p.name for p in folders}
    catalog = set()
    if CATALOG.is_file():
        data = load_json(CATALOG)
        if isinstance(data, list):
            catalog = {x for x in data if isinstance(x, str)}
    batches = [inspect(folder, names, catalog) for folder in folders]
    batches.sort(key=lambda item: item.get("updated") or "", reverse=True)
    return {
        "updated": datetime.now().isoformat(timespec="seconds"),
        "note": "旧批次由现有文件推断。新批次以目录内的 批次.json 为准。此文件不替代 镜头库.json。",
        "batches": batches,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="写入 提示词/工作流.json")
    args = parser.parse_args()
    if args.write:
        skill = Path(__file__).resolve().parents[1]
        install = skill.parent if skill.parent.name == "skills" else skill
        if (skill / "SKILL.md").is_file() and install in INDEX.resolve().parents:
            parser.error("请先切换到工作项目目录，避免在技能安装目录内写入批次。")
    data = collect()
    if args.write:
        LIBRARY.mkdir(exist_ok=True)
        INDEX.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"已写入 {INDEX.relative_to(ROOT)}")
    print(f"批次 {len(data['batches'])}")
    for item in data["batches"]:
        flags = []
        if item["reviewed"]:
            flags.append("评片")
        if item["compared"]:
            flags.append("对照")
        if item["picked"]:
            flags.append("选片")
        if "quality" in item:
            from quality import describe
            report = item["quality"]
            if "first" in report:
                flags.append(describe("首轮", report["first"]))
            flags.append(describe("当前", report["current"]))
        if "quality_error" in item:
            flags.append("验收记录需核对 " + item["quality_error"])
        if not item["in_catalog"]:
            flags.append("未进镜头库")
        prev = f" 上一版 {item['previous']}" if item["previous"] else ""
        extra = (" · " + "、".join(flags)) if flags else ""
        print(f"{item['stage']}\t{item['batch']}\t{item['count']} 镜{prev}{extra}")


if __name__ == "__main__":
    main()
