"""Resolve the optional personal photography profile independently of the working directory."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

import quality

SKILL = Path(__file__).resolve().parents[1]
CONFIG = Path.home() / ".config" / "half-second" / "profile.json"
RECEIPT = "摄影基准.json"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def resource(root, name):
    path = (root / name).resolve(strict=True)
    if root not in path.parents or not path.is_file():
        raise ValueError(f"摄影资料超出配置范围或不可读 {name}")
    return path


def resolve(standalone=False):
    """Only the user's own fixed config may opt in. Never look for profiles in cwd."""
    rules = {name: digest(SKILL / name) for name in (
        "SKILL.md", "references/master-prompt.txt", "references/shot-reading.md",
        "references/scene-actions.json", "scripts/brief_check.py", "scripts/quality.py",
        "scripts/phone_studio.py", "scripts/photo_profile.py", "scripts/pick_scenes.py",
        "scripts/action_check.py", "scripts/scale_check.py",
        "references/pose-checks.md", "references/palettes.json",
        "references/actions.md", "references/studio.md", "references/export.md")}
    stamp = {"profile": "half-second", "phone_model_sha256": digest(SKILL / "scripts/phone_model.py")}
    result = {"stamp": stamp, "skill": str(SKILL), "guides": {}, "references": {}}
    blocked = {}
    if not standalone and (CONFIG.exists() or CONFIG.is_symlink()):
        config = CONFIG.resolve(strict=True)
        data = quality.read(config)
        root = (config.parent / data["root"]).resolve(strict=True)
        if not isinstance(data["profile"], str) or not data["profile"].strip():
            raise ValueError("缺少本机摄影配置名称")
        stamp["profile"] = data["profile"]
        rules["profile"] = digest(config)
        if "phone_model" in data:
            # Verify the explicitly selected local adapter without importing user code.
            model = data["phone_model"]
            path = resource(root, model["path"])
            if digest(path) != model["sha256"]:
                raise ValueError("指定手机模型已变，请重新核对来源")
            stamp["phone_model_sha256"] = model["sha256"]
            result["phone_model"] = dict(model, path=str(path))
        for key, name in data["guides"].items():
            path = resource(root, name)
            result["guides"][key] = str(path)
            rules["guide/" + key] = digest(path)
        if not result["guides"].get("entry"):
            raise ValueError("未指定本机摄影入口")
        limits = resource(root, data["exclusions"])
        blocked = quality.read_exclusions(limits)
        result["exclusions"] = str(limits)
        archived = data.get("archive_sha256", [])
        if not isinstance(archived, list) or not all(isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h) for h in archived):
            raise ValueError("请核对 archive_sha256 的历史成片摘要")
        result["_archived"] = archived
        for code, ref in data["references"].items():
            if not code.strip() or ref.get("origin", "external") != "external" or ref["sha256"] in result["_archived"]:
                raise ValueError(f"{code} 不能登记为外部原图，请将历史成片移出参考清单")
            path = resource(root, ref["path"])
            if digest(path) != ref["sha256"]:
                raise ValueError(f"{code} 原片已变，请重新核对来源")
            if ref["sha256"] in blocked:
                raise ValueError(f"{code} 已被限制，只供复盘")
            if ref["use"] not in ("local", "conditional"):
                raise ValueError(f"{code} 参考用途无效")
            result["references"][code] = dict(ref, path=str(path))
    stamp["rules_sha256"] = sha256(json.dumps(rules, sort_keys=True).encode()).hexdigest()
    return result, blocked


def named(text, code):
    return isinstance(text, str) and re.search(r"(?<![a-zA-Z0-9])" + re.escape(code) + r"(?![a-zA-Z0-9])", text)


def check_originals(shot, refs, blocked, review):
    """Use the user's verified catalog rather than assuming particular filenames or IDs."""
    key = shot["id"]
    roles = shot.get("original_refs")
    if not isinstance(roles, dict) or not {"composition", "light"} <= roles.keys() <= {"composition", "light", "gesture"}:
        raise ValueError(f"{key} original_refs 需列出构图、光线，可补动作")
    plan = shot.get("reference_plan")
    for role, code in roles.items():
        if not isinstance(code, str) or code not in refs or refs[code]["sha256"] in blocked:
            raise ValueError(f"{key} {role} 缺少可用的外部原图 {code}")
        if not named(plan, code):
            raise ValueError(f"{key} reference_plan 未说明 {code} 的用途")
    rest = plan
    for code in sorted(set(roles.values()), key=len, reverse=True):
        rest = rest.replace(code, "")
    if not re.search(r"[^\W\d_]", rest):
        raise ValueError(f"{key} 请补充 reference_plan 的具体观察")
    skin = shot.get("skin_reference", {})
    if skin.get("mode") == "local" and skin.get("source") != roles["light"]:
        raise ValueError(f"{key} 本地肤质来源须与 light 一致")
    if review or "reference_review" in shot:
        notes = shot.get("reference_review")
        if (not isinstance(notes, dict) or notes.keys() != {*roles, "next"}
                or not isinstance(notes.get("next"), str) or not notes["next"].strip()):
            raise ValueError(f"{key} 请填写 reference_review 各项差异和 next 改进或保留理由")
        for role, code in roles.items():
            if not named(notes[role], code) or not re.search(r"[^\W\d_]", notes[role].replace(code, "")):
                raise ValueError(f"{key} reference_review.{role} 需写 {code} 和可见差异")


def check_batch(folder, profile, blocked, record, review=False):
    """Verify evidence against local and batch restrictions. Never infer sent images."""
    receipt = folder / RECEIPT
    stamp = profile["stamp"]
    if not record and quality.read(receipt) != stamp:
        raise ValueError("摄影基准与批次记录不同，请核对入口、规则或模型版本")
    path = folder / "批次.json"
    meta = quality.read(path) if path.is_file() else {}
    if meta.get("profile", stamp["profile"]) != stamp["profile"]:
        raise ValueError("批次与实际入口不同，请核对 profile")
    strict = review or meta.get("require_original_refs")
    archived = set(profile.get("_archived", ()))
    blocked = {**blocked, **quality.exclusions(folder)}
    local = {r["sha256"] for r in profile["references"].values() if r["use"] == "local"}
    shots = quality.read(folder / "镜头.json")
    if not isinstance(shots, list) or not shots:
        raise ValueError("镜头清单为空或格式有误")
    expected = stamp["phone_model_sha256"] if "phone_model" in profile else None
    model_archive = folder / "机身模型" / "phone_model.py"
    if expected and model_archive.exists() and digest(model_archive) != expected:
        raise ValueError("批次归档与指定手机模型不一致")
    for shot in shots:
        studio = shot.get("studio")
        if expected and studio and studio.get("model_sha256") != expected:
            raise ValueError(f"{shot['id']} 渲染记录与指定手机模型不一致")
        key = shot["id"]
        editing = shot.get("capture") == "edit"
        if not editing and (strict or "original_refs" in shot):
            check_originals(shot, profile["references"], blocked, review)
        for field in ("planned_references", "render_references"):
            paths = shot.get(field, [])
            if not isinstance(paths, list):
                raise ValueError(f"{key} 请核对 {field}")
            for name in paths:
                fingerprint = digest(folder / name)
                if fingerprint in local:
                    raise ValueError(f"{key} 此原片仅供本地查看，不能作为附件")
                if fingerprint in blocked:
                    raise ValueError(f"{key} 附件仅供复盘，请换用其他参考")
                if not editing and fingerprint in archived:
                    identity = shot.get("identity_request")
                    if (not isinstance(identity, str) or not identity.strip()
                            or shot.get("reference_roles", {}).get(name) != "身份"
                            or shot.get("skin_reference", {}).get("source") == name):
                        raise ValueError(f"{key} 历史成片仅限用户点名的身份续拍")
        if editing:
            continue
        ref = shot.get("skin_reference", {})
        if ref.get("mode") == "local" and ref.get("source"):
            source = folder / ref["source"]
            if source.is_file() and digest(source) in (archived | blocked.keys()):
                raise ValueError(f"{key} 本地肤质参考仅供复盘")
        for field in ("base", "image"):
            if shot.get(field):
                image = quality.photo(folder, shot[field])
                if image.is_file() and digest(image) in blocked:
                    raise ValueError(f"{key} 该照片仅供复盘")
    if record:
        with receipt.open("x", encoding="utf-8") as handle:
            json.dump(stamp, handle, ensure_ascii=False, indent=2)
            handle.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--standalone", action="store_true", help="只用当前安装包，不读取本机资料")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--record", type=Path, help="核对新批次并首次登记摄影基准，绝不覆盖")
    mode.add_argument("--check", type=Path, help="只读核对批次基准和参考限制")
    parser.add_argument("--review", action="store_true", help="配合 --check 核对外部原图分工和逐镜对照记录")
    args = parser.parse_args()
    if args.review and not args.check:
        parser.error("--review 需要 --check 批次目录")
    try:
        profile, blocked = resolve(args.standalone)
        folder = args.record or args.check
        if folder:
            check_batch(folder.resolve(), profile, blocked, args.record is not None, args.review)
            print("摄影基准与参考限制已核对。实传情况另查生成记录。")
        else:
            profile.pop("_archived", None)
            print(json.dumps(profile, ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError) as exc:
        parser.error(f"摄影基准待核。{exc}")


if __name__ == "__main__":
    main()
