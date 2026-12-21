"""Render a local JSON array of shots into a portable HTML prompt sheet."""

import argparse
from base64 import b64encode
from html import escape
import json
from pathlib import Path

import quality


MASTER = Path(__file__).resolve().parent.parent / "references" / "master-prompt.txt"
PALETTES = MASTER.with_name("palettes.json")

STYLE = Path(__file__).with_suffix(".css").read_text(encoding="utf-8")
SCRIPT = Path(__file__).with_suffix(".js").read_text(encoding="utf-8")


def load_shots(source):
    data = json.loads(source.read_text(encoding="utf-8-sig"))
    if not isinstance(data, list) or not data:
        raise ValueError("请提供非空 JSON 数组")
    for number, shot in enumerate(data, 1):
        if not isinstance(shot, dict):
            raise ValueError(f"第 {number} 项应为对象")
        for key in ("image_name", "sketch_image_name"):
            shot.pop(key, None)
        for key in ("id", "brief", "title", "ratio", "prompt", "image", "sketch", "sketch_image", "render"):
            if key in ("image", "sketch", "sketch_image", "render") and shot.get(key) in (None, ""):
                continue
            value = shot.get(key)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"第 {number} 项的 {key} 应为非空字符串")
            if key not in ("image", "sketch_image"):
                continue
            path = Path(value)
            if path.is_absolute() or path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                raise ValueError(f"第 {number} 项的 {key} 需要 PNG、JPG 或 WebP 的相对路径")
            local = (source.parent / path).resolve()
            if source.parent.resolve() not in local.parents or not local.is_file():
                raise ValueError(f"第 {number} 项图片需在 JSON 所在目录内，找不到 {path}")
            mime = {".png":"png", ".jpg":"jpeg", ".jpeg":"jpeg", ".webp":"webp"}[path.suffix.lower()]
            shot[key + "_name"] = path.as_posix()
            shot[key] = f"data:image/{mime};base64," + b64encode(local.read_bytes()).decode("ascii")
    return data


def batch_with_notes(source):
    """Keep proposed revisions next to the original shot, never in its prompt field."""
    shots = load_shots(source)
    # 只展示当前图经摘要核对的场景验收，避免换图后沿用旧结论。
    reviews = {}
    if source.name == "镜头.json" and source.with_name(quality.MANIFEST).is_file():
        reviews, _ = quality.assess(source.parent)
    for shot in shots:
        shot["scene_result"] = quality.describe_scene(reviews.get(shot["id"], {}).get("current", {}))
    manifest = source.with_name("评片.json")
    if source.name == "镜头.json" and manifest.is_file():
        notes = json.loads(manifest.read_text(encoding="utf-8-sig"))
        if isinstance(notes, dict) and notes.get("mode") == "review":
            by_id = {r["id"]: r for r in notes["rows"]}
            for shot in shots:
                if shot["id"] in by_id:
                    shot["review"] = by_id[shot["id"]]
    return shots


def load_sheet(source):
    """Optional ordered collection. Image paths stay relative to each original batch."""
    root = source.parent.resolve()
    index = root / "镜头库.json"
    if source.name != "镜头.json" or not index.exists():
        return batch_with_notes(source)
    items = json.loads(index.read_text(encoding="utf-8-sig"))
    if not isinstance(items, list) or not items:
        raise ValueError("镜头库.json 需要列出镜头文件")
    result, seen = [], set()
    for item in items:
        if not isinstance(item, str) or Path(item).is_absolute():
            raise ValueError("镜头库只能使用相对路径")
        path = (root / item).resolve()
        if root not in path.parents or path.suffix != ".json" or path in seen:
            raise ValueError(f"镜头文件越界、重复或格式有误 {item}")
        seen.add(path)
        result.extend(batch_with_notes(path))
    return result


def linked_image(url, title):
    if not url:
        return ""
    return f'<img class="image" loading="lazy" src="{escape(url)}" alt="{escape(title)}">'


def pick_badge(shot):
    if shot.get("pick") == "best":
        return '<span class="pick best">★ 当前最佳</span>'
    if shot.get("pick") == "selected":
        if shot.get("pick_scope") == "composition":
            return '<span class="pick composition">✓ 仅构图参考</span>'
        return '<span class="pick">✓ 入选参考</span>'
    return ""


def article(shot, index):
    photo = linked_image(shot.get("image"), shot["title"])
    badge = pick_badge(shot)
    style_label = "沿用构图" if shot.get("pick_scope") == "composition" else "沿用风格"
    style_button = f'<button data-use="style">{style_label}</button>'
    note = f'<p class="pick-note">{escape(shot["pick_note"])}</p>' if badge and shot.get("pick_note") else ""
    if shot.get("grip_review") and not badge:
        style_button = ""
        note = f'<p class="pick-note">握姿反例 · {escape(shot["grip_review"])}</p>'
    if shot.get("scene_result"):
        note += f'<p class="scene-result">{escape(shot["scene_result"])}</p>'
    # 新拍后拟合机身的 base 是本镜底片。旧记录没有 capture，仍按原来的 base 判断。
    edited = shot.get("base") and shot.get("capture") != "fresh"
    original = ""
    if shot.get("render") and shot["render"] != shot["prompt"]:
        heading = "实际编辑指令 · 需原图" if edited else "实际生图用的完整提示词"
        original = f"""<details><summary>{heading}</summary>
<p class="render" data-index="{index}">{escape(shot['render'])}</p>
<button data-copy="render" data-index="{index}">复制完整提示词</button></details>"""
    sketch = linked_image(shot.get("sketch_image"), shot["title"] + " · 分镜草图")
    if shot.get("sketch"):
        sketch += f"""<p class="sketch" data-index="{index}">{escape(shot['sketch'])}</p>
<button data-copy="sketch" data-index="{index}">复制草图提示词</button>"""
    if sketch:
        label = "草图提示词"
        if shot.get("sketch_image"):
            label = "分镜草图与提示词" if shot.get("sketch") else "分镜草图"
        sketch = f'<details><summary>{label}</summary>{sketch}</details>'
    note_block = ""
    if "review" in shot:
        review = shot["review"]
        note_block = f"""<details class="review"><summary>评片和优化稿 · 待试拍</summary>
<p>{escape(review['seen'])}</p><h4>带原图返修</h4>
<p class="edit-word" data-index="{index}">{escape(review['edit'])}</p>
<button data-use="suggest">将建议填入返修区</button>
<h4>独立重拍</h4><p class="reshoot" data-index="{index}">{escape(review['prompt'])}</p>
<button data-copy="reshoot" data-index="{index}">复制独立重拍词</button></details>"""
    copy_label = "复制独立重拍词" if edited and original else "复制提示词"
    file = escape(shot.get("image_name", ""))
    return f"""<article id="shot-{index+1}" data-file="{file}" data-ratio="{escape(shot['ratio'])}">{photo}
<div class="row"><b>{escape(shot['id'])}</b><span>{escape(shot['ratio'])}</span>{badge}</div>
<h3>{escape(shot['title'])}</h3>{note}
<p class="prompt" data-index="{index}">{escape(shot['prompt'])}</p>
<div class="row tools"><button data-copy="prompt" data-index="{index}">{copy_label}</button>
{style_button}<button data-use="edit">只改这条</button></div>
{note_block}{original}{sketch}</article>"""


def palette_panel():
    cards = []
    for i, item in enumerate(json.loads(PALETTES.read_text(encoding="utf-8"))):
        swatches = "".join(
            f'<span><i style="background:{escape(color)}"></i>{escape(name)}<code>{escape(color)}</code></span>'
            for name, color in item["colors"].items()
        )
        cards.append(f"""<div class="swatch-card"><h3>{escape(item['title'])}</h3>
<div class="swatches">{swatches}</div>
<p class="cue" data-index="{i}">{escape(item['cue'])}</p>
<div class="bar"><button data-copy="cue" data-index="{i}">复制穿搭与构图</button><button data-palette="{i}">选用</button></div></div>""")
    return f"""<details id="palettes" class="palettes"><summary>穿搭、配色与构图 · {len(cards)} 组参考</summary>
<p>点击「选用」将穿搭和取景建议加入本次指令。色号供参考，可按现场光线调整。</p>
<div class="grid">{''.join(cards)}</div></details>"""


def render(shots):
    master = MASTER.read_text(encoding="utf-8-sig").strip()
    if not master:
        raise ValueError("母指令文件为空")
    groups = {}
    for index, shot in enumerate(shots):
        groups.setdefault(shot["brief"], []).append(article(shot, index))
    filters = ['<button data-filter="all" aria-pressed="true">全部</button>']
    sections = []
    for i, (brief, items) in enumerate(groups.items()):
        label = escape(brief)
        grid = "grid pairs" if len(items) in (2, 4) else "grid"
        filters.append(f'<button data-filter="g{i}" aria-pressed="false" title="{label}">{label}</button>')
        sections.append(f"""<section id="g{i}" class="group"><div class="bar"><h2>{label}</h2>
<button data-copy="prompt">复制本组</button></div>
<div class="{grid}">{"".join(items)}</div></section>""")
    nav = bulk = ""
    if len(groups) > 1:
        nav = f'<nav aria-label="按文案筛选">{"".join(filters)}</nav>'
        bulk = '<button id="bulk" data-copy="prompt">复制全部提示词</button>'
    ratios = "".join(f"<option>{r}</option>" for r in ("自动", "3:4", "4:5", "9:16", "1:1", "3:2", "16:9"))
    count_options = "".join(f'<option value="{i}">{i}</option>'
                            for i in range(1, 11)) + '<option value="custom">自定</option>'
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data: blob:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>半秒 · 手机场景提示词</title><style>{STYLE}</style></head>
<body><header><h1>半秒 · Half Second</h1><p>离线工具　/　{len(groups)} 组 · {len(shots)} 条提示词　<a href="#library">浏览镜头 ↓</a></p></header>
<main><section class="compose" id="start">
<div class="studio">
<div class="editor">
<div class="routes" role="group" aria-label="创作方式">
<button id="written" aria-pressed="true" aria-controls="brief">按文案</button>
<button id="random" aria-pressed="false" aria-controls="direction">随机一组</button>
<button id="revise" aria-pressed="false" aria-controls="change">单张返修</button></div>
<div class="quick" id="presets"><span>快捷设置</span>
<button id="summer">夏日街头 · 四张</button><button id="wordsOnly">批量只写词</button><button id="ownStyle">自选参考图</button></div>
<input id="local" type="file" accept="image/jpeg,image/png,image/webp" hidden>
<div id="editSource" hidden><label>选择镜头<select id="source"></select></label><div class="bar"><p id="fileHint"></p><button id="ownEdit">选本地底图</button></div></div>
<textarea id="brief" aria-label="新文案" rows="3" placeholder="写一句文案，例如「女生在看书，桌上放着一部手机」。多条文案请换行。"></textarea>
<textarea id="direction" aria-label="随机场景方向" rows="3" hidden placeholder="例如夏日街头，每张一人。留空让 AI 自由选景。"></textarea>
<textarea id="change" aria-label="修改说明" rows="3" hidden placeholder="只写想改的地方，例如保留坐姿和机位，让窗外树影更安静。"></textarea>
<div class="series" id="seriesRow"><label><input id="series" type="checkbox">同系列</label><span id="seriesHint">每行一景，统一光色，默认换人。</span></div>
<div id="applied" hidden><div id="chosenStyle" hidden><span></span><button data-clear="style">移除风格</button></div>
<div id="chosenCue" hidden><span></span><button data-clear="cue">移除配色</button></div></div>
<div class="actions">
<label id="ratioLabel">画幅<select id="ratio">{ratios}</select></label>
<label id="countLabel"><span id="quantity">每条</span><select id="count">{count_options}</select></label>
<label id="customLabel" hidden>自定值<input id="custom" type="number" min="1" step="1" value="5" inputmode="numeric"></label>
<label>输出<select id="mode"></select></label>
</div>
<p id="total" aria-live="polite"></p>
<div class="submit"><button id="assemble">复制通用母指令</button><button id="preview">预览指令</button></div>
<p class="hint">默认用机　<strong id="device">一部银色 18 Pro（项目统一的三维摄影近似模型）</strong>。可在文案中指定其他设备。</p>
<p class="hint">此页只在本机整理指令。新图默认从零生成。要在原图上局部修改，请选「单张返修」并附上原图。</p>
</div>
<aside id="look" hidden aria-label="样片"><button class="hero" aria-label="放大选中样片"></button><div class="bar"><div><strong id="lookTitle"></strong><p id="lookCaption"></p></div>
<button id="applyLook">沿用风格</button></div><div id="thumbs" aria-label="切换样片"></div></aside>
</div>
<div id="master" hidden>{escape(master)}</div></section>
{palette_panel()}
<div class="bar library" id="library"><h2>镜头库</h2><input type="search" id="search" placeholder="搜编号、场景或服装" aria-label="搜索镜头">{bulk}</div>
<p id="empty" hidden>没有匹配的镜头。试试其他关键词，或切换到全部。</p>
{nav}{"".join(sections)}</main>
<a class="back" href="#start">回到创作区 ↑</a>
<div id="notice" role="status"></div>
<dialog id="inspect"><div class="bar"><h2>即将复制的指令</h2><button data-close>关闭</button></div>
<textarea aria-label="指令全文" readonly></textarea><div class="bar"><button id="saveText">保存为 TXT</button><button id="copyView">复制指令</button></div></dialog>
<dialog id="zoom"><div class="bar"><a download id="saveImage">保存原图</a><button data-close>关闭</button></div><img alt=""></dialog>
<dialog id="manual"><form method="dialog"><label>浏览器限制了自动复制，请手动复制选中的内容。
<textarea readonly></textarea></label><button>关闭</button></form></dialog>
<script>{SCRIPT}</script></body></html>
"""


def main():
    parser = argparse.ArgumentParser(description="生成可离线使用的手机场景提示词工具")
    parser.add_argument("source", type=Path, help="JSON 数组")
    parser.add_argument("output", type=Path, help="同目录下的 HTML 文件")
    args = parser.parse_args()
    source, output = args.source.absolute(), args.output.absolute()
    if output.suffix.lower() not in (".htm", ".html") or source.parent.resolve() != output.parent.resolve():
        parser.error("输出应为 JSON 同目录下的 .html 或 .htm 文件")
    if source.resolve() == output.resolve() or output.is_symlink():
        parser.error("请指定独立的 HTML 输出文件")
    try:
        shots = load_sheet(source)
        output.write_text(render(shots), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(f"已导出 {len(shots)} 个镜头至 {output.name}")


if __name__ == "__main__":
    main()
