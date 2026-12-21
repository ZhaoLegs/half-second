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


def review(shot, *, young_asian=False, light_materials=False, portrait=False, texture=False, folder=None, record=None):
    text = next((value.strip() for value in (shot.get("render"), shot.get("prompt"))
                 if isinstance(value, str) and value.strip()), "")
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path, help="含镜头.json 的批次目录")
    parser.add_argument("--young-asian", action="store_true", help="简报要求年轻亚洲人物时检查描述")
    parser.add_argument("--light-materials", action="store_true", help="浅色用材时提示深木色与棕黄滤镜")
    parser.add_argument("--portrait", action="store_true", help="复核露脸新拍的肤质参考、笑容和浅色窗景面光")
    parser.add_argument("--texture", action="store_true", help="包含 --portrait，逐镜核查拟传原片、实传附件与未传原因")
    args = parser.parse_args()
    source = args.batch / "镜头.json"
    try:
        shots = json.loads(source.read_text(encoding="utf-8-sig"))
        if not isinstance(shots, list) or not shots or not all(isinstance(s, dict) for s in shots):
            parser.error("镜头.json 应为非空镜头对象列表")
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
    for index, shot in enumerate(shots, 1):
        record = records.get(str(shot.get("id", index)))
        for note in review(shot, young_asian=args.young_asian, light_materials=args.light_materials,
                           portrait=args.portrait, texture=args.texture, folder=args.batch, record=record):
            print(shot.get("id", index), note)


if __name__ == "__main__":
    main()
