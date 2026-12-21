"""只读复核批次的中文摄影词。仅作提示，不检查照片。"""

import argparse
import json
from pathlib import Path
import re


NEGATIVE = re.compile(r"(?:避开|避免|禁止|去掉|去除|排除|远离|没有|无|别用|不(?:要|用|加|带|选|含|出现|使用|采用|是|做|留))[^，,。；;\n]*")
PRESERVE = re.compile(r"^(?:请)?(?:编辑|局部返修|只改|仅改|只修)|(?:保留|沿用|锁定|保持)(?:原片|原图|原人|人物|身份|同一人)|同人续拍|不换人")
NO_CAST = re.compile(r"空景|静物|无人入镜|不露脸|不见人脸|手部特写|(?:仅|只)(?:拍|见|露出?|有|保留|出现)[^，。]{0,8}(?:手|前臂)")
PERSON = re.compile(r"男|女|人物|模特|青年|大学生|年轻人|朋友|情侣|两人|人像|岁|亚洲人|亚裔|[他她]坐")
ASIAN = re.compile(r"亚洲|亚裔|东亚|南亚|中亚|西亚|华裔|华人|中国人|中国[男女]")
YOUNG = re.compile(r"年轻|青年|大学生|(?:1[89]|2\d|十[八九]|二十[一二三四五六七八九多]?)\s*岁")
TONE = re.compile(r"(?:黑|深色?)?胡桃木|深(?:棕|褐)?色?的?木(?:色|墙|桌|纹|饰面|板|质|背景)?|(?:棕黄|黄棕|褐黄|暖棕)色?(?:的)?(?:滤镜|色调|调色|调子)")


def review(shot, *, young_asian=False, light_materials=False):
    text = next((value.strip() for value in (shot.get("render"), shot.get("prompt"))
                 if isinstance(value, str) and value.strip()), "")
    if not text:
        return ["缺少摄影词"]
    if (shot.get("base") and shot.get("capture") != "fresh") or PRESERVE.search(text):
        return []
    positive = NEGATIVE.sub("", text)
    notes = []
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
    args = parser.parse_args()
    source = args.batch / "镜头.json"
    try:
        shots = json.loads(source.read_text(encoding="utf-8-sig"))
        if not isinstance(shots, list) or not shots or not all(isinstance(s, dict) for s in shots):
            parser.error("镜头.json 应为非空镜头对象列表")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print("仅供人工复核。用户指定和保留原片要求优先。")
    for index, shot in enumerate(shots, 1):
        for note in review(shot, young_asian=args.young_asian, light_materials=args.light_materials):
            print(shot.get("id", index), note)


if __name__ == "__main__":
    main()
