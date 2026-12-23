"""随机选择手机摄影分镜并输出 JSON。只读本地分镜库，不生成图片。"""

import argparse
import json
from pathlib import Path
import random


CATALOG = Path(__file__).resolve().parents[1] / "references" / "scene-actions.json"
PREFERRED = {"语音", "视频交流", "横拍", "竖拍"}


def variety(group):
    """比较动作、姿态、机位、握法和手机可见面的丰富程度。"""
    return (
        len({s["action"] for s in group}),
        len({s["pose"] for s in group}),
        len({s["angle"] for s in group}),
        len({s["hold"] for s in group}),
        len({s["action_plan"]["visible"] for s in group}),
    )


def choose(scenes, count, seed=None, skip=()):
    """按场景 ID 排除指定选项。固定分镜库与随机种子可重现选择顺序。"""
    ids = {s["id"] for s in scenes}
    if len(ids) != len(scenes):
        raise ValueError("分镜 id 必须唯一")
    excluded = set(skip)
    unknown = excluded - ids
    if unknown:
        raise ValueError("未知分镜 " + ", ".join(sorted(unknown)))
    pool = [s for s in scenes if s["id"] not in excluded]
    if not 1 <= count <= len(pool):
        raise ValueError(f"可用分镜为 {len(pool)} 个，请检查 --count 和 --skip")

    rng = random.Random(seed)
    rng.shuffle(pool)
    # 保留从全库抽取的机会。后续同分候选沿用打乱后的顺序。
    preferred = [s for s in pool if s["action"] in PREFERRED]
    first = preferred[-1] if preferred and rng.random() < 0.75 else pool[-1]
    group = [first]
    pool.remove(first)

    def rank(scene):
        # 三镜组先争取两种握法和两个观察面，再偏好语音、视频和拍摄。
        diversity = variety(group + [scene])
        contrast = (diversity[3] > 1, diversity[4] > 1) if len(group) >= 2 else ()
        return (diversity[:3], contrast, scene["action"] in PREFERRED,
                scene["action"] != "接听", diversity[3:])

    while len(group) < count:
        candidate = max(pool, key=rank)
        group.append(candidate)
        pool.remove(candidate)
    return group


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=3, help="选取数量，默认三镜")
    parser.add_argument("--seed", type=int, help="固定选景顺序，成片仍随生成工具变化")
    parser.add_argument("--skip", nargs="+", default=[], help="跳过的分镜 id，用空格分隔")
    args = parser.parse_args()
    try:
        scenes = json.loads(CATALOG.read_text(encoding="utf-8"))
        result = choose(scenes, args.count, args.seed, args.skip)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
