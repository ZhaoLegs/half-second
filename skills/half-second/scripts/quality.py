"""将逐张看图的结论绑定到文件，分别统计首轮与当前版本。只用 Python 标准库。"""

import argparse
from hashlib import sha256
import json
from pathlib import Path

CRITERIA = ("人物与肤质", "持机动作", "身体姿态", "场景简洁度", "手机与界面", "系列一致性")
REQUIRED_STATES = ("通过", "需修", "待核")
STATES = REQUIRED_STATES + ("不适用",)
INTENT_STATES = ("符合", "偏差", "需修", "待核")
REVIEWS = {
    "intent": ("原词", INTENT_STATES),
    "composition": ("构图", REQUIRED_STATES),
    "tone": ("色调", REQUIRED_STATES),
    "stubble": ("胡茬", STATES),
}
MANIFEST = "验收.json"
MANIFEST_VERSION = 2


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def exclusions(folder):
    """按照片内容匹配后续反馈，保留历史判定，不把同编号的新照片误作反例。"""
    path = folder.resolve().parent / "参考限制.json"
    if not path.is_file():
        return {}
    entries = read(path)
    if not isinstance(entries, dict):
        raise ValueError("参考限制.json 需要按图片摘要登记")
    for key, item in entries.items():
        if (len(key) != 64 or any(c not in "0123456789abcdef" for c in key)
                or not isinstance(item, dict) or not isinstance(item.get("reason"), str)
                or not item["reason"].strip() or not isinstance(item.get("fix", ""), str)):
            raise ValueError(f"无效的参考限制 {key}")
    return entries


def photo(folder, name):
    if not isinstance(name, str) or not name or Path(name).is_absolute():
        raise ValueError(f"需要批次内的图片相对路径 {name!r}")
    path = (folder / name).resolve()
    if folder.resolve() not in path.parents or path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
        raise ValueError(f"图片超出批次或格式不支持 {name}")
    return path


def empty_reviews():
    return {field: {"status": "待核", "note": ""} for field in REVIEWS}


def template(folder, name):
    path = photo(folder, name)
    if not path.is_file() or not path.stat().st_size:
        raise ValueError(f"找不到原片或文件为空 {name}")
    return {"image": name, "sha256": sha256(path.read_bytes()).hexdigest(),
            "checks": dict.fromkeys(CRITERIA, "待核"), **empty_reviews(),
            "skin": "", "note": "", "fix": ""}


def initialize(folder, shots, revision, first, originals):
    """首轮须显式指认。已编辑的镜头只有另存首稿才能进首轮统计。"""
    if revision and (first or originals):
        raise ValueError("返修批次只记当前版，请在原批次登记首轮")
    if originals.keys() - shots.keys():
        raise ValueError("首稿编号在镜头清单中不存在")
    rows = {}
    for key, shot in shots.items():
        rows[key] = row = {}
        image = shot.get("image")
        original = originals.get(key) or shot.get("initial_image")
        edited = any(shot.get(k) for k in ("base", "initial_render", "intermediate_render"))
        if not revision and original:
            row["first"] = template(folder, original)
        elif first and image and not edited:
            row["first"] = template(folder, image)
        if image and row.get("first", {}).get("image") != image:
            row["current"] = template(folder, image)
        if "first" in row and image:
            same = row["first"]["sha256"] == row.get("current", row["first"])["sha256"]
            if same and edited:
                raise ValueError(f"{key} 已有编辑记录，不能把当前版登记为首稿")
            if same and "current" in row:
                raise ValueError(f"{key} 首稿与当前版内容相同，请只登记一份")
    if not any(rows.values()):
        raise ValueError("本批没有可验收的成片")
    with (folder / MANIFEST).open("x", encoding="utf-8") as f:
        json.dump({"version": MANIFEST_VERSION, "rows": rows}, f, ensure_ascii=False, indent=2)
        f.write("\n")


def pending(reason):
    return {"status": "待核", "note": reason, "checks": dict.fromkeys(CRITERIA, "待核"),
            **empty_reviews(), "skin": "", "fix": ""}


def check_review(name, field, review):
    label, states = REVIEWS[field]
    if not isinstance(review, dict) or review.get("status") not in states:
        raise ValueError(f"{name} 请在 {field}.status 中选择{'、'.join(states)}")
    status, note = review["status"], review.get("note")
    if not isinstance(note, str) or (status != "待核" and not note.strip()):
        raise ValueError(f"{name} 请在 {field}.note 中记录{label}核对依据")
    return {"status": status, "note": note.strip()}


def evaluate(folder, entry, *, version=1):
    if not entry:
        return pending("未登记原片")
    if not isinstance(entry, dict):
        raise ValueError("每次验收应为一条记录")
    path = photo(folder, entry.get("image"))
    if not path.is_file() or not path.stat().st_size:
        return pending("原片缺失")
    if sha256(path.read_bytes()).hexdigest() != entry.get("sha256"):
        return pending("图片内容已变，重新看图后再判定")
    checks = entry.get("checks")
    if not isinstance(checks, dict) or set(checks) != set(CRITERIA) or any(v not in STATES for v in checks.values()):
        raise ValueError(f"{path.name} 需要六个有效检查项")
    skin = entry.get("skin")
    if not isinstance(skin, str):
        raise ValueError(f"{path.name} 需要文本字段 skin 记录肤质观察")
    if checks["人物与肤质"] in ("通过", "需修") and not skin.strip():
        raise ValueError(f"{path.name} 请在 skin 中单独记录肤质观察")
    note, fix = entry.get("note", ""), entry.get("fix", "")
    if not isinstance(note, str) or not isinstance(fix, str):
        raise ValueError("观察和返修建议须为文本")
    applicable = set(checks.values()) - {"不适用"}
    if not applicable:
        raise ValueError(f"{path.name} 不能全部不适用")
    if applicable != {"待核"} and not note.strip():
        raise ValueError(f"{path.name} 缺少画面依据")
    result = {**entry, "skin": skin.strip(), "note": note.strip(), "fix": fix.strip()}
    result.pop("excluded", None)
    # 旧清单只计入实际记录的核对项。原词细节偏差单列，不影响技术通过。
    for field, (label, _) in REVIEWS.items():
        if field not in entry:
            if version == 1:
                continue
            raise ValueError(f"{path.name} 缺少{label}核对项 {field}")
        result[field] = check_review(path.name, field, entry[field])
        applicable.add(result[field]["status"])
    if "需修" in applicable and not fix.strip():
        raise ValueError(f"{path.name} 缺少针对问题的返修词")
    status = "需修" if "需修" in applicable else "待核" if "待核" in applicable else "通过"
    result["status"] = status
    return result


def totals(results):
    results = list(results)
    passed = sum(e["status"] == "通过" for e in results)
    failed = sum(e["status"] == "需修" for e in results)
    n = len(results)
    waiting = n - passed - failed
    return {"total": n, "passed": passed, "failed": failed, "pending": waiting,
            "percent": round(100 * passed / n, 1) if n and not waiting else None}


def describe(label, counts):
    if not counts:
        return ""
    n, ok, pending_count = counts["total"], counts["passed"], counts["pending"]
    if pending_count:
        return f"{label}通过 {ok}/{n} · 待核 {pending_count} 张"
    return f"{label}通过 {ok}/{n}（{counts['percent']:g}%）"


def assess(folder, *, init=False, first=False, originals=None):
    records = read(folder / "镜头.json")
    if not isinstance(records, list) or not records or not all(
            isinstance(s, dict) and isinstance(s.get("id"), str) and s["id"].strip() for s in records):
        raise ValueError("缺少有效的镜头编号")
    shots = {s["id"]: s for s in records}
    if len(shots) != len(records):
        raise ValueError("同批镜头编号不能重复")
    meta = read(folder / "批次.json") if (folder / "批次.json").is_file() else {}
    _, separator, suffix = folder.name.rpartition("-v")
    revision = bool(meta.get("previous") or meta.get("mode") == "返修" or int(meta.get("version", 1)) > 1
                    or folder.name.endswith("重拍") or (separator and suffix.isdecimal() and int(suffix) > 1))
    if init:
        initialize(folder, shots, revision, first, originals or {})
    data = read(folder / MANIFEST)
    rows = data.get("rows") if isinstance(data, dict) else None
    if not isinstance(rows, dict) or rows.keys() - shots.keys():
        raise ValueError("验收清单中存在未知镜头或缺少 rows")
    version = data.get("version", 1)
    excluded = exclusions(folder)
    if type(version) is not int or version not in (1, MANIFEST_VERSION):
        raise ValueError(f"不支持的验收清单版本 version={version!r}")
    result = {}
    for key, shot in shots.items():
        row = rows.get(key, {})
        if not isinstance(row, dict) or row.keys() - {"first", "current"}:
            raise ValueError(f"{key} 请分别记录 first 和 current")
        if revision and "first" in row:
            raise ValueError(f"{key} 返修批次不能重复统计首轮")
        initial = evaluate(folder, row.get("first"), version=version) if not revision else None
        current = row.get("current")
        if initial and initial.get("sha256") and isinstance(current, dict) and initial["sha256"] == current.get("sha256"):
            raise ValueError(f"{key} 同一张图只能登记一次")
        if not shot.get("image"):
            latest = pending("尚未出图")
        elif current and isinstance(current, dict) and current.get("image") == shot["image"]:
            latest = evaluate(folder, current, version=version)
        elif not current and initial and initial.get("image") == shot["image"]:
            latest = initial
        else:
            latest = pending("缺少这版图片的验收记录")
        for entry in (initial, latest):
            if entry and entry.get("sha256") in excluded:
                entry["excluded"] = excluded[entry["sha256"]]
        result[key] = {"first": initial, "current": latest}
    summary = {k: totals(row[k] for row in result.values()) for k in ("first", "current") if k != "first" or not revision}
    return result, summary


def describe_entry(entry):
    issues = "、".join(k for k, v in entry["checks"].items() if v == "需修")
    reviews = []
    for field, (label, _) in REVIEWS.items():
        review = entry.get(field)
        reviews.append(f"{label}{review['status']} {review['note']}".strip() if review else f"{label}未记录")
    restriction = entry.get("excluded")
    if restriction:
        return f"仅供复盘 · {restriction['reason']} · 历史验收{entry['status']} " + restriction.get("fix", "")
    return " · ".join(filter(None, (entry["status"], *reviews, issues, entry["note"], entry["fix"])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="包含镜头.json 的批次目录")
    parser.add_argument("--init", action="store_true", help="仅新建验收.json，默认仅记录当前版")
    parser.add_argument("--first", action="store_true", help="确认未返修的镜头均为首轮原片，配合 --init")
    parser.add_argument("--original", action="append", default=[], metavar="ID=文件", help="另存的首轮原片，相对批次目录")
    parser.add_argument("--check", action="store_true", help="当前版存在需修、待核或被限制的镜头时退出码为 1")
    args = parser.parse_args()
    if (args.first or args.original) and not args.init:
        parser.error("登记原片需要 --init")
    try:
        originals = dict(item.split("=", 1) for item in args.original)
        if len(originals) != len(args.original) or not all(originals.values()):
            raise ValueError("请为每个镜头提供唯一的首稿文件")
        result, summary = assess(args.folder, init=args.init, first=args.first, originals=originals)
    except FileExistsError:
        parser.error("已存在验收记录，未覆盖。直接运行可核对结果")
    except (OSError, ValueError, TypeError) as error:
        parser.error(str(error))
    print(args.folder.name, describe("首轮", summary.get("first")), describe("当前", summary["current"]))
    for key, row in result.items():
        first, latest = row["first"], row["current"]
        if first and first is not latest and first.get("image"):
            print(key, "首轮", describe_entry(first))
        print(key, "当前", describe_entry(latest))
    blocked = any(row["current"].get("excluded") for row in result.values())
    if blocked:
        print("历史统计保留。当前稿含参考限制，不可作为合格样片。")
    return int(args.check and (blocked or summary["current"]["passed"] != len(result)))


if __name__ == "__main__":
    raise SystemExit(main())
