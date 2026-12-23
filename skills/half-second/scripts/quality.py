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
SCENE_BASE = {"use": "手机用途", "support": "身体支点", "face_light": "面部受光"}
TEXTURE_REVIEWS = {"skin_response": "人物质感", "phone_finish": "机身质感"}
CAMPAIGN_REVIEWS = {
    "first_read": "缩图第一眼与干扰物",
    "interaction": "遮住手机后损失的动作线索",
    "light_priority": "脸、指节与银边的受光和主次",
}
SCENE_REVIEWS = {**SCENE_BASE, "proportion": "人物、手与机身的整体比例",
                 "ad_impact": "广告视觉冲击力", **TEXTURE_REVIEWS, **CAMPAIGN_REVIEWS}
MANIFEST = "验收.json"
MANIFEST_VERSION = 2


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def exclusions(folder):
    """按照片内容匹配后续反馈，保留历史判定，不把同编号的新照片误作反例。"""
    path = folder.resolve().parent / "参考限制.json"
    return read_exclusions(path) if path.is_file() else {}


def read_exclusions(path):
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


def empty_reviews(fields=REVIEWS):
    return {field: {"status": "待核", "note": ""} for field in fields}


def scene_fields(require_scene_review, require_ad_impact, require_texture_review=False,
                 require_campaign_review=False, require_proportion_review=False):
    fields = SCENE_BASE.copy() if require_scene_review else {}
    if require_proportion_review:
        fields["proportion"] = SCENE_REVIEWS["proportion"]
    if require_ad_impact or require_campaign_review:
        fields["ad_impact"] = SCENE_REVIEWS["ad_impact"]
    if require_texture_review:
        fields.update(TEXTURE_REVIEWS)
    if require_campaign_review:
        fields.update(CAMPAIGN_REVIEWS)
    return fields


def template(folder, name):
    path = photo(folder, name)
    if not path.is_file() or not path.stat().st_size:
        raise ValueError(f"找不到原片或文件为空 {name}")
    return {"image": name, "sha256": sha256(path.read_bytes()).hexdigest(),
            "checks": dict.fromkeys(CRITERIA, "待核"), **empty_reviews(),
            "skin": "", "note": "", "fix": ""}


def initialize(folder, shots, revision, first, originals, *, require_scene_review=False,
               require_ad_impact=None, require_texture_review=False, require_campaign_review=False,
               strict_campaign=False, require_proportion_review=False):
    """首轮须显式指认。已编辑的镜头只有另存首稿才能进首轮统计。"""
    if revision and (first or originals):
        raise ValueError("返修批次只记当前版，请在原批次登记首轮")
    if originals.keys() - shots.keys():
        raise ValueError("首稿编号在镜头清单中不存在")
    if require_ad_impact is None:
        require_ad_impact = require_scene_review
    require_campaign_review = require_campaign_review or strict_campaign
    # 只在新建商拍首稿时默认启用。读取旧清单时不根据 strict_campaign 追加要求。
    require_proportion_review = require_proportion_review or (first and require_campaign_review)
    fields = scene_fields(require_scene_review, require_ad_impact, require_texture_review,
                          require_campaign_review, require_proportion_review)
    rows = {}
    for key, shot in shots.items():
        rows[key] = row = {}
        image = shot.get("image")
        original = originals.get(key) or shot.get("initial_image")
        edited = (bool(shot.get("base")) and shot.get("capture") != "fresh"
                  or bool(shot.get("initial_render") or shot.get("intermediate_render")))
        if not revision and original:
            row["first"] = template(folder, original)
        elif first and image and not edited:
            row["first"] = template(folder, image)
        if image and row.get("first", {}).get("image") != image:
            row["current"] = template(folder, image)
        if fields:
            for entry in row.values():
                entry["scene_review"] = empty_reviews(fields)
        if "first" in row and image:
            same = row["first"]["sha256"] == row.get("current", row["first"])["sha256"]
            if same and edited:
                raise ValueError(f"{key} 已有编辑记录，不能把当前版登记为首稿")
            if same and "current" in row:
                raise ValueError(f"{key} 首稿与当前版内容相同，请只登记一份")
    if not any(rows.values()):
        raise ValueError("本批没有可验收的成片")
    manifest = {"version": MANIFEST_VERSION, "rows": rows}
    if "ad_impact" in fields:
        # 保留新清单的验收要求，逐镜漏填时也能和旧版三项清单区分。
        manifest["require_ad_impact"] = True
    if require_texture_review:
        manifest["require_texture_review"] = True
    if require_proportion_review:
        manifest["require_proportion_review"] = True
    if require_campaign_review:
        manifest["require_campaign_review"] = True
        manifest["strict_campaign"] = True
        if require_scene_review:
            manifest["require_scene_review"] = True
    with (folder / MANIFEST).open("x", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
        f.write("\n")


def pending(reason):
    return {"status": "待核", "note": reason, "checks": dict.fromkeys(CRITERIA, "待核"),
            **empty_reviews(), "skin": "", "fix": ""}


def check_review(name, field, review, *, rule=None):
    label, states = rule or REVIEWS[field]
    if not isinstance(review, dict) or review.get("status") not in states:
        raise ValueError(f"{name} 请在 {field}.status 中选择{'、'.join(states)}")
    status, note = review["status"], review.get("note")
    if not isinstance(note, str) or (status != "待核" and not note.strip()):
        raise ValueError(f"{name} 请在 {field}.note 中记录{label}核对依据")
    return {"status": status, "note": note.strip()}


def evaluate(folder, entry, *, version=1, require_scene_review=False, require_ad_impact=None,
             require_texture_review=False, require_campaign_review=False, strict_campaign=False,
             require_proportion_review=False):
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
    # 旧清单默认只计入实际记录的核对项。严格复核时缺项待核，不补写历史。
    for field, (label, _) in REVIEWS.items():
        if field not in entry:
            if version == 1:
                if strict_campaign:
                    applicable.add("待核")
                continue
            raise ValueError(f"{path.name} 缺少{label}核对项 {field}")
        result[field] = check_review(path.name, field, entry[field])
        applicable.add(result[field]["status"])
    result.pop("campaign_deviation", None)
    if strict_campaign and result.get("intent", {}).get("status") == "偏差":
        result["campaign_deviation"] = True
        applicable.add("待核")
    # 兼容无开关的历史清单，仅在已登记第四项时核对它。缺项留待核，不改写记录。
    scene = result.pop("scene_review", {})
    if require_ad_impact is None:
        require_ad_impact = require_scene_review and isinstance(scene, dict) and "ad_impact" in scene
    fields = scene_fields(require_scene_review, require_ad_impact, require_texture_review,
                          require_campaign_review or strict_campaign, require_proportion_review)
    if fields:
        if not isinstance(scene, dict):
            raise ValueError(f"{path.name} 的 scene_review 须为对象")
        reviews = empty_reviews(fields)
        for field, label in fields.items():
            if field in scene:
                states = STATES if field in TEXTURE_REVIEWS else REQUIRED_STATES
                reviews[field] = check_review(path.name, f"scene_review.{field}", scene[field],
                                              rule=(label, states))
            applicable.add(reviews[field]["status"])
        result["scene_review"] = reviews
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


def check_hardware(folder, shot):
    """逐镜核对 fit 导出物及批次模型。只读证据，不执行归档脚本。"""
    studio = shot.get("studio")
    if not isinstance(studio, dict):
        raise ValueError("缺少 studio 三维机身记录")
    folder = folder.resolve()
    name = studio.get("directory")
    if not isinstance(name, str) or not name or Path(name).is_absolute() or ".." in Path(name).parts:
        raise ValueError("studio.directory 须为批次内的相对目录")
    directory = (folder / name).resolve()
    if folder not in directory.parents or not directory.is_dir():
        raise ValueError(f"三维目录不存在或超出批次 {name}")

    def evidence(root, filename):
        path = (root / filename).resolve()
        if root not in path.parents or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"{filename} 缺失、为空或超出目录")
        return path

    def record(filename):
        data = read(evidence(directory, filename))
        if not isinstance(data, dict):
            raise ValueError(f"{filename} 须为对象")
        return data

    model = evidence(folder, "机身模型/phone_model.py")
    if sha256(model.read_bytes()).hexdigest() != studio.get("model_sha256"):
        raise ValueError("model_sha256 与批次机身模型不一致")
    evidence(directory, "phone.blend")
    render = record("render.json")
    if render.get("model_sha256") != studio["model_sha256"]:
        raise ValueError("render.json 缺少匹配的 model_sha256，请用批次机身模型重新渲染")
    if render.get("pose", False) is not None:
        raise ValueError("缺少正式机身渲染，握姿预演不能交付")
    if render.get("screen_sha256", False) is not None:
        raise ValueError("需要无屏幕贴图的机身渲染")
    if render.get("body_mm") != [71.9, 150, 8.75]:
        raise ValueError("机身尺寸与指定模型不符")
    check = record("check.json")
    placement = record("placement.json")
    if placement != render.get("settings") or placement.get("original") != check.get("original"):
        raise ValueError("拟合参数与渲染或底片记录不一致")
    composite = evidence(directory, "composite.png")
    if photo(folder, shot.get("image")) != composite:
        raise ValueError("image 必须指向本镜头三维目录中的 composite.png")
    paths = {"original": photo(folder, shot.get("base")),
             "layer": evidence(directory, "phone.png"), "composite": composite}
    for field, path in paths.items():
        if not path.is_file() or not path.stat().st_size or sha256(path.read_bytes()).hexdigest() != check.get(field):
            raise ValueError(f"{path.name} 缺失或与 check.json 中的 {field} 摘要不符")
    if check["original"] == check["composite"]:
        raise ValueError("合成图与底片相同")


def arm_notes(folder):
    """只给同一编号、同一张照片附加复核提示，保留人工结论。"""
    path = folder / "姿态复核.json"
    if not path.is_file():
        return {}
    report = read(path)
    if not isinstance(report, dict) or not isinstance(report.get("images"), list):
        raise ValueError("姿态复核.json 缺少 images 列表")
    notes = {}
    for item in report["images"]:
        if not isinstance(item, dict) or not all(isinstance(item.get(k), str) for k in ("id", "sha256")):
            raise ValueError("姿态复核记录缺少编号或图片摘要")
        arms = item.get("arm_projection", {})
        if not isinstance(arms, dict):
            raise ValueError("arm_projection 应为左右臂记录")
        sides = [label for side, label in (("left", "左"), ("right", "右"))
                 if isinstance(arms.get(side), dict) and arms[side].get("status") == "review"]
        if sides:
            notes[item["id"], item["sha256"]] = "、".join(sides) + "前臂投影偏长，确认机位、肘点及腕部透视"
    return notes


def review_flags(record, filename):
    flags = {}
    for flag in ("require_scene_review", "require_ad_impact", "require_texture_review",
                 "require_campaign_review", "strict_campaign", "require_proportion_review"):
        if flag in record:
            if not isinstance(record[flag], bool):
                raise ValueError(f"{filename} 的 {flag} 只能为 true 或 false")
            flags[flag] = record[flag]
    return flags


def assess(folder, *, init=False, first=False, originals=None, require_hardware=False, strict_campaign=False):
    if init and strict_campaign:
        raise ValueError("--strict-campaign 仅供只读复核，不能和 --init 同用")
    records = read(folder / "镜头.json")
    if not isinstance(records, list) or not records or not all(
            isinstance(s, dict) and isinstance(s.get("id"), str) and s["id"].strip() for s in records):
        raise ValueError("缺少有效的镜头编号")
    shots = {s["id"]: s for s in records}
    if len(shots) != len(records):
        raise ValueError("同批镜头编号不能重复")
    meta = read(folder / "批次.json") if (folder / "批次.json").is_file() else {}
    batch_flags = review_flags(meta, "批次.json")
    # 即使漏填开关，半秒批次与声明了设备的镜头也必须核验。旧版无设备信息的统计保持原口径。
    require_hardware = (require_hardware or meta.get("require_hardware") is True
                        or meta.get("profile") == "half-second")
    _, separator, suffix = folder.name.rpartition("-v")
    revision = bool(meta.get("previous") or meta.get("mode") == "返修" or int(meta.get("version", 1)) > 1
                    or folder.name.endswith("重拍") or (separator and suffix.isdecimal() and int(suffix) > 1))
    projection_notes = arm_notes(folder)
    if init:
        initialize(folder, shots, revision, first, originals or {}, **batch_flags)
    data = read(folder / MANIFEST)
    rows = data.get("rows") if isinstance(data, dict) else None
    if not isinstance(rows, dict) or rows.keys() - shots.keys():
        raise ValueError("验收清单中存在未知镜头或缺少 rows")
    saved_flags = review_flags(data, MANIFEST)
    if strict_campaign or saved_flags.get("strict_campaign") or batch_flags.get("strict_campaign"):
        # 商拍严格复核时，保留两份记录中任一方要求的检查项。
        review_options = {flag: True for flags in (saved_flags, batch_flags) for flag in flags if flags[flag]}
        review_options["strict_campaign"] = True
    else:
        # 历史清单的场景三项只由批次开关决定。
        saved_flags.pop("require_scene_review", None)
        review_options = {**saved_flags, **batch_flags}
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
        initial = None if revision else evaluate(folder, row.get("first"), version=version, **review_options)
        current = row.get("current")
        if initial and initial.get("sha256") and isinstance(current, dict) and initial["sha256"] == current.get("sha256"):
            raise ValueError(f"{key} 同一张图只能登记一次")
        if not shot.get("image"):
            latest = pending("尚未出图")
        elif current and isinstance(current, dict) and current.get("image") == shot["image"]:
            latest = evaluate(folder, current, version=version, **review_options)
        elif not current and initial and initial.get("image") == shot["image"]:
            latest = initial
        else:
            latest = pending("缺少这版图片的验收记录")
        if tip := projection_notes.get((key, latest.get("sha256"))):
            latest = {**latest, "arm_review": tip}
        plan = shot.get("action_plan")
        declared = ("studio" in shot or shot.get("visible_face") not in (None, "none")
                    or isinstance(plan, dict) and plan.get("visible") not in (None, "none"))
        if declared or (require_hardware and shot.get("visible_face") != "none"):
            # 同一张照片可能还用于首轮统计，不能覆盖原有人工记录。
            latest = {**latest, "hardware_required": True}
            try:
                check_hardware(folder, shot)
            except (OSError, RuntimeError, ValueError) as error:
                latest.update(status="需修", hardware_error=str(error))
        for entry in (initial, latest):
            if entry and entry.get("sha256") in excluded:
                entry["excluded"] = excluded[entry["sha256"]]
        result[key] = {"first": initial, "current": latest}
    summary = {k: totals(row[k] for row in result.values()) for k in ("first", "current") if k != "first" or not revision}
    return result, summary


def describe_scene(entry):
    return " · ".join(f"{SCENE_REVIEWS[field]}{review['status']} {review['note']}".strip()
                      for field, review in entry.get("scene_review", {}).items())


def describe_entry(entry):
    issues = "、".join(k for k, v in entry["checks"].items() if v == "需修")
    reviews = []
    for field, (label, _) in REVIEWS.items():
        review = entry.get(field)
        reviews.append(f"{label}{review['status']} {review['note']}".strip() if review else f"{label}未记录")
    reviews.append(describe_scene(entry))
    restriction = entry.get("excluded")
    if restriction:
        return f"仅供复盘 · {restriction['reason']} · 历史验收{entry['status']} " + restriction.get("fix", "")
    status = entry["status"]
    if status == "待核" and entry.get("campaign_deviation"):
        status = "待核（商拍与原词有偏差）"
    return " · ".join(filter(None, (status, *reviews, issues, entry["note"], entry["fix"])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="包含镜头.json 的批次目录")
    parser.add_argument("--init", action="store_true", help="仅新建验收.json，默认仅记录当前版")
    parser.add_argument("--first", action="store_true", help="确认未返修的镜头均为首轮原片，配合 --init")
    parser.add_argument("--original", action="append", default=[], metavar="ID=文件", help="另存的首轮原片，相对批次目录")
    parser.add_argument("--check", action="store_true", help="当前版存在需修、待核或被限制的镜头时退出码为 1")
    parser.add_argument("--require-hardware", action="store_true", help="逐镜核对三维机身、底片与合成证据")
    parser.add_argument("--strict-campaign", action="store_true", help="只读复核商拍细项，原词偏差记待核，已有需修项优先")
    args = parser.parse_args()
    if (args.first or args.original) and not args.init:
        parser.error("登记原片需要 --init")
    try:
        originals = dict(item.split("=", 1) for item in args.original)
        if len(originals) != len(args.original) or not all(originals.values()):
            raise ValueError("请为每个镜头提供唯一的首稿文件")
        result, summary = assess(args.folder, init=args.init, first=args.first, originals=originals,
                                 require_hardware=args.require_hardware, strict_campaign=args.strict_campaign)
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
        if "arm_review" in latest:
            print(key, "姿态提示", latest["arm_review"])
        if "hardware_error" in latest:
            print(key, "三维硬件验收未通过", latest["hardware_error"])
    blocked = any(row["current"].get("excluded") for row in result.values())
    if blocked:
        print("历史统计保留。当前稿含参考限制，不可作为合格样片。")
    strict = args.require_hardware or any(row["current"].get("hardware_required") for row in result.values())
    check = args.check or (strict and not args.init)
    return int(check and (blocked or summary["current"]["passed"] != len(result)))


if __name__ == "__main__":
    raise SystemExit(main())
