"""只读复核批次的中文摄影词。仅作提示，不检查照片。"""

import argparse
import json
from pathlib import Path
import re


NEGATIVE = re.compile(r"(?:避开|避免|禁止|去掉|去除|排除|远离|没有|无|别用|不(?:要|用|加|带|选|含|出现|使用|采用|是|做|留))[^，,。；;\n]*")
EDIT = re.compile(r"^(?:请)?(?:编辑|局部返修|只改|仅改|只修)")
PRESERVE = re.compile(r"(?:保留|沿用|锁定|保持)(?:原片|原图|原人|人物|身份|同一人)|同人续拍|不换人")
NO_CAST = re.compile(r"空景|静物|无人入镜|不露脸|不见人脸|手部特写|(?:仅|只)(?:拍|见|露出?|有|保留|出现)[^，。]{0,8}(?:手|前臂)")
PERSON = re.compile(r"男|女|人物|模特|青年|大学生|年轻人|朋友|情侣|两人|人像|岁|亚洲人|亚裔|[他她]坐")
ASIAN = re.compile(r"亚洲|亚裔|东亚|南亚|中亚|西亚|华裔|华人|中国人|中国[男女]")
YOUNG = re.compile(r"年轻|青年|大学生|(?:1[89]|2\d|十[八九]|二十[一二三四五六七八九多]?)\s*岁")
TONE = re.compile(r"(?:黑|深色?)?胡桃木|深(?:棕|褐)?色?的?木(?:色|墙|桌|纹|饰面|板|质|背景)?|(?:棕黄|黄棕|褐黄|暖棕)色?(?:的)?(?:滤镜|色调|调色|调子)")


# 只提醒可能相互抵消的描述。不给画面评分，也不自动修改原词。
FLAT_EYE = re.compile(
    r"眼(?:尾|角)(?:自然|完全)?(?:平展|平缓|抹平)|(?:极浅|没有|无|抹掉|抹去|消除)(?:的)?(?:眼角|眼尾|笑|表情)纹")
RESPONSE = re.compile(r"(?<!不)笑(?!纹)|嘴角.{0,6}(?:扬|翘)|眯眼")
MOVEMENT = re.compile(r"(?:下眼睑|眼尾|眼下|脸颊|颧(?:面|骨))[\u4e00-\u9fff]{0,6}(?:收紧|轻收|挤|托|抬|牵|上提)|(?:抬|托|牵|挤).{0,4}(?:下眼睑|眼尾|眼下|脸颊)")
PALE_WINDOW = re.compile(r"白纱|纱帘|白墙|白衣|白色(?:房间|室内|工作室)|浅色|浅灰|飘窗|白窗台|象牙白|奶白")
FACE = r"(?:眼下|眉骨|近眼|鼻[翼侧]|脸[颊侧]|[远近]颊|颧[骨面]|下颌|耳前|半边脸|脸(?=暗面))"
SHADE = r"(?:影|暗|转灰|灰阶|半调|浅灰|暖灰)"
TURN = re.compile(FACE + r"[^，。；,;\n]{0,10}" + SHADE + "|" + SHADE + r"[^，。；,;\n]{0,6}" + FACE)


def skin_role(role):
    """只核对声明的用途，不把身份、设备或泛称的风格当作肤质。"""
    if not isinstance(role, str):
        return False
    positive = re.sub(r"(?:不(?:借|含|参考|传|用|作|涉及|包括)|排除|禁止)[^，。；,;]*", "", role)
    return bool(re.search(r"肤质|肤理|肤色|肤感|肌理|皮肤|面部质感|眼下短影", positive))


def call_notes(shot, record):
    """只在实发后对读独立记录，不要求写词阶段预填真实调用。"""
    paths = shot.get("render_references")
    actual = shot.get("render")
    notes = []
    if not isinstance(actual, str) or not actual.strip():
        notes.append("未记录实发词 render，不能用草稿证明调用。")
    valid = isinstance(paths, list) and all(isinstance(p, str) and p.strip() for p in paths)
    if not valid:
        notes.append("缺少有效的实传清单 render_references，确认没有附件才填 []。")
    if record is None:
        notes.append("缺少本镜生成记录，附件与实发词待核。")
        return notes
    prompt = record.get("actual_prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        notes.append("生成记录缺少 actual_prompt，不能从镜头记录补猜实发词。")
    elif prompt != actual:
        notes.append("生成记录与实发词不一致，请核对本次调用。")
    if not valid:
        return notes
    count = record.get("attachment_count")
    if type(count) is not int or count != len(paths) or record.get("render_references") != paths:
        notes.append("生成记录缺少附件证据或与实传清单不一致，请核对数量、来源和次序。")
    # 数组保留调用次序，用途按路径核对，身份和握姿等非肤质附件也需逐项一致。
    roles = shot.get("reference_roles", {})
    if (not isinstance(roles, dict) or len(roles) != len(paths) or set(roles) != set(paths)
            or not all(isinstance(r, str) and r.strip() for r in roles.values())
            or record.get("reference_roles", {}) != roles):
        notes.append("附件用途 reference_roles 缺失或不一致，请按实传清单逐项核对镜头和生成记录。")
    return notes


def reference_notes(shot, *, texture=False, folder=None, record=None):
    """计划不能证明实传。若有独立调用记录再交叉核对，最终以工具调用为准。"""
    ref = shot.get("skin_reference")
    if not isinstance(ref, dict) or ref.get("mode") not in ("local", "text", "planned", "attached"):
        return ["肤质参照未标明。请区分拟传、本地看图、纯文字和实际传图。"]
    if not all(isinstance(ref.get(k), str) and ref[k].strip() for k in ("source", "detail")):
        return ["请注明肤质参照来源和借用的光影细节。"]
    mode, source = ref["mode"], ref["source"]
    paths, roles = shot.get("render_references"), shot.get("reference_roles")
    if mode == "planned":
        if paths is not None or record is not None or shot.get("image") or shot.get("base"):
            return ["仍标拟传。请按本镜真实调用更新肤质参照方式，核查遗漏的附件。"]
        planned = shot.get("planned_references")
        if not isinstance(planned, list) or source not in planned:
            return ["拟传肤质图未列入 planned_references。"]
        if folder is not None and not (folder / source).is_file():
            return ["拟传肤质图文件不可读，请核对原片路径或记录未传原因。"]
        return []
    sent = mode == "attached" or paths is not None or record is not None or shot.get("image") or shot.get("base")
    notes = call_notes(shot, record) if texture and sent else []
    if mode == "attached":
        if not isinstance(paths, list) or source not in paths:
            notes.append("肤质参照声称传图，实传清单中没有对应附件。")
        if not isinstance(roles, dict) or not skin_role(roles.get(source)):
            notes.append("请在 reference_roles 中明确这张附件的肤质用途，仅借身份或握姿不算。")
    elif texture:
        reason = ref.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            notes.append("未实传肤质参考。核对可用且获准的原片，若仅转述请在 skin_reference.reason 说明原因。")
        if isinstance(paths, list) and isinstance(roles, dict) and any(
                isinstance(p, str) and skin_role(roles.get(p)) for p in paths):
            notes.append("实际附件注明肤质用途，和 local/text 记录不符。")
    return notes


def portrait_notes(shot, text, **options):
    if NO_CAST.search(text) or re.search(r"只见背影|只拍背影|背面特写|背对镜头|不露正脸", text):
        return []
    notes = reference_notes(shot, **options)
    if RESPONSE.search(text) and FLAT_EYE.search(text) and not MOVEMENT.search(text):
        notes.append("笑意与眼周平展的要求可能冲突。若只想淡化静态纹，保留笑时脸颊托起下眼睑的变化。")
    if "窗" in text and PALE_WINDOW.search(text) and not TURN.search(text):
        notes.append("浅色窗景中未识别到脸部明暗交界。核对光从哪一侧转暗，避免窗台和浅衣盖过表情。")
    return notes


def shot_text(shot):
    return next((value.strip() for value in (shot.get("render"), shot.get("prompt"))
                 if isinstance(value, str) and value.strip()), "")


def review(shot, *, young_asian=False, light_materials=False, portrait=False, texture=False, folder=None, record=None):
    text = shot_text(shot)
    if not text:
        return ["缺少摄影词"]
    if shot.get("capture") == "edit" or shot.get("base") and shot.get("capture") != "fresh":
        return []
    preserved = PRESERVE.search(text)
    if EDIT.match(text) or (preserved and shot.get("capture") != "fresh"):
        return []
    notes = portrait_notes(shot, text, texture=texture, folder=folder, record=record) if portrait or texture else []
    if preserved:
        return notes
    positive = NEGATIVE.sub("", text)
    if young_asian and PERSON.search(positive) and not NO_CAST.search(text):
        if not (ASIAN.search(positive) and YOUNG.search(positive)):
            notes.append("选角未明确年轻亚洲人，请核对本次简报")
    if light_materials:
        for word in dict.fromkeys(TONE.findall(positive)):
            notes.append(f"复核「{word}」是否符合本次光色与用材")
    return notes


# 这些是分镜选择和原词摘录，不能用来推断成片真的对上了焦或动作。
CAMPAIGN_CHOICES = {
    "lead": ("机身", "动作", "反应"),
    "layout": ("人左机右", "人右机左", "上下", "前后", "其他"),
    "view": ("仰拍", "平视", "俯拍", "顶拍", "越肩", "其他"),
}
CAMPAIGN_LINES = {"moment": "用机引起的可见动作", "focus": "焦点与退让的景物", "light": "光线和材质"}
PHONE_FACES = {"back": "机背", "front": "屏幕", "edge": "窄边"}
GRIP = re.compile(
    r"(左右手|[单左右双]手|[一两]只?手)(?:单独|屈肘|自然|分别|一起|轻|稳)*(?:[将把]手机)?"
    r"([横竖]?)[着向屏]?[握持拿举托拍]"
    r"(?=机|[着住起]?(?:[，,。；;\n]|$)|[^，,。；;\n]{0,20}(?:手机|机身|裸机|iPhone|18\s*Pro))", re.I)
PHONE_AXIS = re.compile(r"(?:手机|机身)(?:保持|呈|为)?([横竖])(?=[直向屏着置握持拍])|"
                        r"([横竖])(?=[着向屏]?[握持拿举托拍][着住起]?(?:手机|机身))")
NEGATED_GRIP = re.compile(r"(?:不[再必许能让]|别让|勿|[别不](?=[单左右双一两横竖]))[^，,。；;\n]*")


def phone_grip(shot, text):
    """仅比较明确的持机手数、手机方向和可见面。画幅和计划握法不能证明实际写法。"""
    plan = shot.get("action_plan")
    face = shot.get("visible_face") or (plan.get("visible") if isinstance(plan, dict) else None)
    if not isinstance(face, str) or face not in PHONE_FACES:
        return None
    positive = NEGATED_GRIP.sub("", NEGATIVE.sub("", text))
    grips = GRIP.findall(positive)
    hands = {hand for hand, _ in grips}
    axes = {axis for _, axis in grips if axis}
    axes.update(a or b for a, b in PHONE_AXIS.findall(positive))
    if len(hands) != 1 or len(axes) != 1 or "免手持" in positive:
        return None
    count = "双手" if hands.pop() in ("左右手", "双手", "两手", "两只手") else "单手"
    return count, axes.pop(), PHONE_FACES[face]


def campaign_notes(shots, records, folder, lock=None):
    """核对新拍组的实发内容。局部编辑不参与排重，指定连拍仅免除重复提示。"""
    notes, group, grips = [], [], []
    for i, shot in enumerate(shots, 1):
        if shot.get("capture") == "edit" or shot.get("base") and shot.get("capture") != "fresh":
            continue
        key = str(shot.get("id", i))
        text = shot_text(shot)
        plan = shot.get("campaign")
        if not isinstance(plan, dict):
            notes.append((key, "缺少 campaign 分镜，先定第一眼、机位和人机位置。"))
            plan = {}
        else:
            for field, choices in CAMPAIGN_CHOICES.items():
                if plan.get(field) not in choices:
                    notes.append((key, f"campaign.{field} 请选择 {'、'.join(choices)}。"))
            for field, label in CAMPAIGN_LINES.items():
                quote = plan.get(field)
                if not isinstance(quote, str) or not quote.strip() or quote.strip() not in text:
                    notes.append((key, f"campaign.{field} 未落实到摄影词，请摘录{label}的原句。"))
        if not EDIT.match(text):
            group.append(plan)
            grips.append((key, phone_grip(shot, text)))
        # 即使只拍手或背影，实际附件及其用途也要与独立记录一致。
        record = records.get(key)
        if "render_references" in shot or record is not None or shot.get("base") or shot.get("image"):
            for note in call_notes(shot, record):
                notes.append((key, note))
            paths = shot.get("render_references")
            if isinstance(paths, list):
                for name in paths:
                    if isinstance(name, str) and name.strip() and not (folder / name).is_file():
                        notes.append((key, f"找不到实传附件 {name}，请核对实际来源。"))
                planned = shot.get("planned_references")
                if isinstance(planned, list) and planned != paths:
                    reason = shot.get("reference_change")
                    if not isinstance(reason, str) or not reason.strip():
                        notes.append((key, "计划与实传附件不同，请在 reference_change 说明改动和原因。"))
    if len(group) >= 3 and not (isinstance(lock, str) and lock.strip()):
        for name, label in (("layout", "人机位置"), ("view", "机位"), ("lead", "第一眼")):
            first = group[0].get(name)
            if first in CAMPAIGN_CHOICES[name] and first != "其他" and all(p.get(name) == first for p in group):
                notes.append(("整组", f"{label}全为「{first}」。按用机动作重排一镜，指定统一时记录 campaign_lock。"))
        grip = grips[0][1]
        if grip and all(value == grip for _, value in grips):
            keys = "、".join(key for key, _ in grips)
            count, axis, face = grip
            alternative = "双手横拍" if count == "单手" else "单手竖持"
            notes.append(("整组", f"{keys} 均为{count}{axis}持、露出{face}。按用途选一镜试试{alternative}、"
                          "借支点免手持，或改从侧面、越肩取景。指定统一时记录 campaign_lock。"))
    return notes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path, help="含镜头.json 的批次目录")
    parser.add_argument("--young-asian", action="store_true", help="简报要求年轻亚洲人物时检查描述")
    parser.add_argument("--light-materials", action="store_true", help="浅色用材时提示深木色与棕黄滤镜")
    parser.add_argument("--portrait", action="store_true", help="复核露脸新拍的肤质参考、笑容和浅色窗景面光")
    parser.add_argument("--texture", action="store_true", help="包含 --portrait，逐镜核查拟传原片、实传附件与未传原因")
    parser.add_argument("--campaign", action="store_true", help="检查新拍商拍分镜、原句和实际调用，包含 --texture")
    parser.add_argument("--check", action="store_true", help="存在待核提示时退出码为 1，默认仅提示")
    args = parser.parse_args()
    source = args.batch / "镜头.json"
    try:
        shots = json.loads(source.read_text(encoding="utf-8-sig"))
        if not isinstance(shots, list) or not shots or not all(isinstance(s, dict) for s in shots):
            parser.error("镜头.json 应为非空镜头对象列表")
        meta = args.batch / "批次.json"
        info = json.loads(meta.read_text(encoding="utf-8-sig")) if meta.is_file() else {}
        if not isinstance(info, dict):
            parser.error("批次.json 需要对象")
        campaign = args.campaign or info.get("require_campaign_review") is True
        if campaign:
            args.texture = True
        records = {}
        report = args.batch / "生成记录.json"
        if args.texture and report.is_file():
            data = json.loads(report.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict) or not isinstance(data.get("shots"), list):
                parser.error("生成记录.json 需要 shots 数组")
            for row in data["shots"]:
                if not isinstance(row, dict) or not isinstance(row.get("id"), str) or row["id"] in records:
                    parser.error("生成记录需要唯一的镜头 id")
                records[row["id"]] = row
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print("仅供人工复核。用户指定和保留原片要求优先。")
    issues = campaign_notes(shots, records, args.batch, info.get("campaign_lock")) if campaign else []
    for index, shot in enumerate(shots, 1):
        record = records.get(str(shot.get("id", index)))
        for note in review(shot, young_asian=args.young_asian, light_materials=args.light_materials,
                           portrait=args.portrait, texture=args.texture, folder=args.batch, record=record):
            issues.append((str(shot.get("id", index)), note))
    for key, note in dict.fromkeys(issues):
        print(key, note)
    return int(args.check and bool(issues))


if __name__ == "__main__":
    raise SystemExit(main())
