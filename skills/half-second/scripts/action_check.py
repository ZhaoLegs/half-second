"""只读复核镜头的可选动作分镜、实际摄影词和附件记录。不能代替看图。"""

import argparse
import json
from pathlib import Path
import re


FIELDS = {
    "trigger": "什么事让人物在此刻用手机",
    "owner": "谁持机、另一只手做什么，免手持时写手机放在哪里",
    "support": "手机的重量落在哪只手或哪个支点上",
    "gaze": "人物此刻看向哪里，眼睛不入镜也可以直写",
    "moment": "快门按下时能看见的一个瞬间",
    "visible": "摄影机看见正面 front 还是机背 back",
}
FACES = {"front": "正面", "back": "机背"}
EDIT = re.compile(r"^(?:请)?(?:编辑|局部返修|只改|仅改|只修|保留原片)")
NEGATIVE = re.compile(r"(?:避免|禁止|不要|没有|无需|不必|不再|不[露见拍显让能]|看不见|不可见|别让)[^，,。；;\n]*")
SEQUENCE = re.compile(r"先[^。；;\n]+再|然后|随后|接着又")
MULTIPLE = re.compile(r"两人|二人|双人|同伴|朋友|同学|另一[个位]人|另一位|同行者|伙伴|配角")
FINDER = re.compile(r"取景[框器]|相机预览|屏幕预览")
LANDSCAPE_PHONE = re.compile(r"横机(?!位)|横屏(?:拍摄|取景|开孔|手机)|横[握持拿](?:着|住)?(?:一部)?(?:银色)?\s*(?:手机|机身|iPhone|\d+\s*Pro)|"
                             r"手机横[放置拿拍持握屏]|横[放置]的?手机|(?:双手|两手|持机)横[握持拿拍]", re.I)
THREE_LENSES = re.compile(r"三摄|[三3][颗枚](?:黑色|大|圆|后置|主){0,4}镜头")
TWO_HANDS = re.compile(r"(?:双手|两手|左右手)(?:分别|一起|各自|共同|各|分|轻)?(?:横?[握持拿托举拍]|横屏取景)")
REACH = re.compile(r"(?:双臂|两臂|手臂|前臂|双手|两手|手机)[^，,。；;\n]{0,10}"
                   r"(?<![不未])(?:伸出|伸直|打直|送出|前伸|前送|推远)|(?<![不未])伸(?:直)?(?:双臂|手臂)")
WIDE = re.compile(r"(?<![非不])(?<!不用)广角|(?<![\d.])[12]\d\s*(?:mm|毫米)", re.I)
STAND = r"(?:支架|台架|书挡|桌架|谱架|琴架|挡条|托边)"
HANDS_FREE = re.compile(r"免手持|(?:手机|机身|机底)(?:独立|自行)?[竖横平]?(?:固定|底部|[放立置靠倚架夹搁落在])"
                        rf"[^，,。；;\n]{{0,8}}{STAND}|{STAND}(?:上|里|托住|承托|夹住|撑住)的?(?:手机|机身|机底)")
VOICE = re.compile(r"发语音|录语音|唇[边前下]|嘴唇|嘴边")
SPEAKING = re.compile(r"发语音|录语音|近嘴语音|口述|(?:机底|底端|底边|手机)[^，,。；;\n]{0,8}(?:嘴角|嘴边|嘴唇|唇[边前下])")
LOW_PHONE = re.compile(r"(?:机底|底端|底边|手机|机身)[^。；;\n]{0,20}(?:相隔一掌|[距离]嘴(?:角)?一掌)|"
                       r"(?:机底|底端|底边|手机|机身)[^，,。；;\n]{0,8}停在胸前")
WEIGHT = re.compile(r"托底|托[着住]?(?:手机|机身)?(?:下角|短边|一端|底角|底边)|承重|撑住|分托")
TO_CAMERA = re.compile(r"(?<![不没未别勿非])(?:直视|看向|望向|看着|回望|看)(?:摄影师|摄影镜头|观众|镜头)(?!里|内|中|前的|后的)")
GRIP = r"(?:持机|握机|[斜竖横]?[握持拿托举][着住]?(?:一部)?(?:银色)?\s*(?:手机|机身|iPhone))"
BUSY = (r"(?:撑(?:住|着|在)?(?:地|坐|身后|身体|桌|座椅|台阶)|托[腮颏]|扶[着住]?(?:帽|栏杆|扶手)|"
        r"拉[着住]?(?:行李)?箱|握[着住]?(?:拉杆|笔|车把|扶手)|[打撑举]伞|写字|"
        r"[拿端提拎握][着住]?(?:水杯|杯|包|袋|咖啡|行李|球拍)|揉面)")
TASK = f"({GRIP}|{BUSY})"
HAND = re.compile(r"([左右双])手(?:还|正|也|又|同时|正在|在身后|轻)*" + TASK
                  + r"(?:(?:同时|还|又|并|兼)(?:要|在)?" + TASK + ")?", re.I)


def camera_view(face):
    # “屏幕朝本人”“手指绕过机背”都不表示摄影机能拍到这一面。
    return re.compile(r"(?:只见|仅见|斜见|露出|只露|仅露|(?:镜头|摄影机|相机)只?(?:可见|看见)|拍到)(?:手机的?)?" + face
                      + "|" + face + r"(?:清晰|完整|自然)?(?:可见|入镜|露出|朝向?(?:摄影机|镜头|相机))")


VIEWS = {"front": camera_view(r"(?:正面玻璃|正面屏幕|手机正面|屏幕)"),
         "back": camera_view(r"(?:机背|手机背面|背部三摄)")}


def hand_roles(text, source, notes):
    """只比较明确的同一人、同一时刻。托底、按键与握机可以协作。"""
    if MULTIPLE.search(text) or SEQUENCE.search(text) or ("她" in text and "他" in text) or ("男" in text and "女" in text):
        return set()
    grip, busy = set(), {}
    for side, first, second in HAND.findall(text):
        for action in filter(None, (first, second)):
            for hand in ("左右" if side == "双" else side):
                if re.fullmatch(GRIP, action, re.I):
                    grip.add(hand)
                else:
                    busy[hand] = action
    for hand in sorted(grip.intersection(busy)):
        notes.append(f"{source}中{hand}手既持机又{busy[hand]}，请把其中一件事交给空手，或给手机找独立支点")
    return grip


def clean(value):
    return value.strip() if isinstance(value, str) else ""


def review(shot):
    notes = []
    plan = shot.get("action_plan", {})
    if not isinstance(plan, dict):
        notes.append("action_plan 应为分镜对象，未做分镜可省略整个字段")
        plan = {}
    elif "action_plan" in shot:
        for field, hint in FIELDS.items():
            if not clean(plan.get(field)):
                notes.append(f"请补写 action_plan.{field}，说明{hint}")
    visible = clean(plan.get("visible"))
    if visible and visible not in FACES:
        notes.append("action_plan.visible 只填 front 或 back，按摄影机位置判断")
        visible = ""
    face = clean(shot.get("visible_face"))
    if visible and face and face not in {visible, "unknown"}:
        notes.append(f"分镜 visible={visible} 与 visible_face={face} 不一致，请按机位统一可见面")

    moment = NEGATIVE.sub("", clean(plan.get("moment")))
    if SEQUENCE.search(moment):
        notes.append("moment 写了连续动作，请只留快门这一刻，把起因移到 trigger")
    roles = "，".join(clean(plan.get(k)) for k in ("owner", "support", "moment"))
    planned = hand_roles(NEGATIVE.sub("", roles), "分镜", notes)
    text = clean(shot.get("render")) or clean(shot.get("prompt"))
    # 新拍记录也会保留本轮建模前的底片，旧记录仍将 base 视为返修来源。
    if (shot.get("base") and shot.get("capture") != "fresh") or EDIT.search(text):
        return notes
    positive = NEGATIVE.sub("", text)
    actual = hand_roles(positive, "摄影词", notes)
    if len(planned) == len(actual) == 1 and actual != planned:
        notes.append(f"分镜用{next(iter(planned))}手持机，摄影词用{next(iter(actual))}手，请按人物自己的左右统一")

    if face == "mixed":
        return notes
    seen = {key for key, pattern in VIEWS.items() if pattern.search(positive)}
    expected = visible or face
    if (expected == "front" and FINDER.search(NEGATIVE.sub("", clean(plan.get("gaze"))))
            and not MULTIPLE.search(positive + roles) and not SEQUENCE.search(positive)
            and not re.search(r"自拍|镜面|合影|倒影|两位|多人", positive)
            and TO_CAMERA.search(positive)):
        notes.append("分镜要求看取景器，摄影词却要求看向摄影师。拍眼前景物时，让摄影师从持机肩后顺着取景方向拍")
    if len(seen) > 1:
        notes.append("摄影词同时要求正面和机背入镜，请保留摄影机看得见的一面")
    elif seen and expected in FACES and expected not in seen:
        notes.append(f"摄影词拍到{FACES[next(iter(seen))]}，记录为{FACES[expected]}，请先核对机位再改可见面")
    elif len(seen) == 1 and expected in {"", "unknown"}:
        expected = next(iter(seen))

    refs = shot.get("render_references", [])
    faces = shot.get("reference_faces", {})
    if not isinstance(refs, list) or not all(clean(ref) for ref in refs):
        notes.append("render_references 请填实际传入的图片文件名数组，无附件可写 []")
    elif not isinstance(faces, dict):
        notes.append("reference_faces 应按附件路径记录 front、back 或 edge")
    elif expected in FACES or expected == "edge":
        for ref in refs:
            if ref not in faces:
                continue
            name = Path(ref).name
            side = clean(faces[ref])
            if side not in FACES and side != "edge":
                notes.append(f"请核对附件 {name} 的可见面，仅填 front、back 或 edge")
            elif (side == "back" and expected in ("back", "edge")
                    and re.search("(?:屏幕|玻璃)[朝向]上", positive)
                    and VOICE.search(positive + moment)):
                notes.append("口述时屏幕向上却带了机背特写。若机位只见薄边，移除机背附件与三摄细节，按实际可见面记录")
            elif expected in FACES and side in FACES and side != expected:
                notes.append(f"附件 {name} 展示{FACES[side]}，本镜拍{FACES[expected]}，请换同面参考或用文字描述")
    # 分镜可以说明手机在支架上，但手持时的承重和距离要在实发词里落实。
    scene = NEGATIVE.sub("", roles) + "。" + positive
    if shot.get("capture") != "edit" and not HANDS_FREE.search(scene):
        if SPEAKING.search(positive) and LOW_PHONE.search(positive) and "免提" not in scene:
            notes.append("近嘴语音的机底可能偏低。先屈肘抬到嘴角附近，给唇线留缝，避免低头凑手机。")
        if (LANDSCAPE_PHONE.search(positive) and TWO_HANDS.search(scene)
                and re.search("跟拍|追拍|取景", positive) and not WEIGHT.search(positive)):
            notes.append("横拍只写了握法，补清哪端承重、哪指操作，避开镜组和闪光灯。")
    return notes


def light_and_grip(scene, hands_free):
    """只给与场景相关的目检提示，不能据此判定照片有问题。"""
    notes = []
    if re.search("窗光|舷窗|[侧车船]窗|窗边|窗前|窗框|窗旁", scene):
        notes.append("缩小看窗框有没有抢过近眼。放大查额颊亮面在哪里收住，耳侧暗面是否有层次，指节和机身边缘是否同向接光。")
    prop = re.search("冰棒|冰棍|水杯|咖啡杯|花束", scene)
    if prop:
        notes.append(f"遮住{prop.group()}看动作。若颜色或锐度抢过表情，让它退到边缘、略虚或出画。")
    if re.search("泳池|池畔|池边", scene):
        notes.append("看水纹、池沿与椅背线有没有切过手腕和脸。给发顶、两肘和承重边留出空间。")
    if hands_free:
        return notes
    if (LANDSCAPE_PHONE.search(scene) and TWO_HANDS.search(scene)
            and not re.search("看(?:横屏)?(?:视频|电影|直播)|刷剧|追剧|玩游戏", scene)):
        notes.append("从取景目标沿后摄查到视线、肩和肘。两手分托，食指错落。放大看指尖是否遮住闪光灯或镜圈，指缘有无异常色斑。")
    if SPEAKING.search(scene) and "免提" not in scene:
        notes.append("开口时机底朝嘴角、留一小段空气，手腕顺接前臂。底边被挡就标待核，别从机背推断孔位。")
    return notes


def viewing_notes(shot):
    """列出这张分镜的原图复核要点，不从图像推断结论。"""
    text = clean(shot.get("render")) or clean(shot.get("prompt"))
    plan = shot.get("action_plan")
    if not isinstance(plan, dict):
        plan = {}
    edge = shot.get("visible_face") == "edge"
    owner, support, gaze, moment, face = (
        clean(plan.get(k)) for k in ("owner", "support", "gaze", "moment", "visible"))
    notes = []
    scene = NEGATIVE.sub("", "。".join((owner, support, moment, text)))
    hands_free = HANDS_FREE.search(scene)
    extra = light_and_grip(scene, hands_free)
    if not edge and not any(clean(plan.get(key)) for key in FIELDS):
        # 只写摄影词时也保留能直接判断的场景提示。
        if not hands_free and not LANDSCAPE_PHONE.search(scene):
            return extra
        face = clean(shot.get("visible_face"))
    if not hands_free:
        notes.append("拟合前先对照同机位原图。肩肘腕能否接到掌根？手和手机是否一起近大？分开查单指宽、指缝和指尖伸入机背的长度。")
    if hands_free:
        notes.append("确认机底托边或夹具的支点和接触影。双手各有去处，检查是否多出一只扶手机的手。")
        if re.search("琴键|钢琴|琴架|谱架", scene) and re.search("近景|特写|半身|中景|拍到腰|取到腰", scene):
            notes.append("从近侧肩沿肘、腕追到手指。检查画面下沿是否恰切肘尖，若手臂出画，核对前臂能否自然接回袖口。")
    if edge:
        if not hands_free and VOICE.search(NEGATIVE.sub("", text)):
            notes.append("侧拍口述，查唇前距离、机底与托机手。玻璃朝上时镜头凸起应在下方，遮挡处不猜孔位。")
        if clean(shot.get("inspect")):
            notes.append(clean(shot["inspect"]))
        return notes + extra
    if moment:
        notes.append("遮住界面，核对能否认出「" + moment + "」")
    if owner and support:
        notes.append(f"追到承重点　{owner}。{support}。")
    if gaze:
        notes.append("视线目标　" + gaze + "。被遮挡时仅记可见的朝向。")
    if face in FACES:
        blocker = "支点" if hands_free else "手指"
        notes.append(f"摄影师应见{FACES[face]}。检查{blocker}遮挡和机身透视。")

    # 分镜和实发词只决定要看哪里。横构图本身不说明手机横放。
    if not hands_free and re.search(r"贴(?:近|在|着)?(?:自己(?:的)?)?[左右]?耳|接听电话", scene):
        notes.append("从听筒沿同侧耳、持机手腕和肘追到肩。若另一手在遮阳，分别确认两臂如何接回身体。")
    if (not hands_free and face == "front" and re.search(r"[左右]手[^，。；]{0,5}(?:持机|握机|握[住着]?(?:竖机|手机)|拿手机)", owner)
            and not re.search(r"双手|横机(?!位)|横屏|自拍|镜像|镜中|倒影", scene)):
        notes.append("背后看未镜像竖屏时，先按肩肘认出实际持机侧，再核对拇指根是否在同侧边框。整套换手和单独接反手掌要分开记。")
    if re.search(r"(?:手(?!机)|臂|肘|掌)[^，,。；;\n]{0,8}(?:椅背|座椅|扶手|身后|背后)", scene):
        notes.append("分人从两肩沿袖口追到肘、腕和手，检查持机手是否多接出第三条前臂。遮挡处只记可见部分。")
    if "中景" in scene and re.search(r"俯拍|高机位|越肩|肩(?:之?后|外稍高|高处)|后上方|高处向下", scene):
        notes.append("同时看上下边，发顶上方与弯肘下方是否都留有环境，支点有没有切出画面。")
    if LANDSCAPE_PHONE.search(scene):
        if not hands_free and TWO_HANDS.search(scene):
            notes.append("双手横拍时，从左右肩分别追到肘、腕和机身两端。对照两侧上臂与前臂的投影长短，看透视和遮挡能否解释差异。")
            if REACH.search(scene) and WIDE.search(scene):
                notes.append("广角伸臂时看近侧前臂是否被拉长。若肘几乎伸直，可把手机略收回、肘稍弯，或让摄影师退后取景。")
        if face == "front":
            notes.append("若有前摄开孔，核对它是否随手机横转到短边一侧，遮住时不推断位置。")
        elif face == "back" and THREE_LENSES.search(scene):
            notes.append("机背转为横向时，检查整块相机平台是否随短边转动。三颗镜头分别核对，区分指尖遮挡与缺失。")
    if clean(shot.get("inspect")):
        notes.append(clean(shot.get("inspect")))
    elif hands_free:
        return notes + extra
    elif FINDER.search(gaze) and face == "front":
        notes.append("查人物有没有回头亮屏，拇指根能否接回持机手，目标是否完整，预览是否同向。")
    elif MULTIPLE.search(gaze) and re.search("同一|共看|一起", gaze):
        notes.append("分开看两人的眼神和笑意。机顶与下巴留缝，托机的肘只连回一个人。")
    elif re.search("开口|唇下|发语音|轻声问", moment) and face == "front":
        notes.append("看机底与唇线之间的空气、侧视玻璃宽度和肘下留白。抬肘时手腕顺接前臂。")
    return notes + extra


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path, help="含镜头.json 的批次目录")
    parser.add_argument("--look", action="store_true", help="按分镜或实际摄影词列出看原图时的核对要点")
    args = parser.parse_args()
    source = args.batch / "镜头.json"
    try:
        shots = json.loads(source.read_text(encoding="utf-8-sig"))
        if not isinstance(shots, list) or not shots or not all(isinstance(s, dict) for s in shots):
            parser.error("镜头.json 应为非空镜头对象列表")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print("仅供人工复核。只查文字和附件记录，仍需看图确认手、支点与视线。")
    for index, shot in enumerate(shots, 1):
        for note in review(shot):
            print(shot.get("id", index), note)
        if args.look:
            notes = viewing_notes(shot)
            if notes:
                print(shot.get("id", index), clean(shot.get("title")), "· 原图待看")
                for note in notes:
                    print("  -", note)


if __name__ == "__main__":
    main()
