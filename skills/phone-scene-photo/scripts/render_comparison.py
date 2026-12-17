"""Compare existing shots or review them with unrendered prompt revisions."""

import argparse
from base64 import b64encode
from functools import lru_cache
from html import escape
import json
from pathlib import Path
import re

from render_sheet import load_shots, pick_badge


@lru_cache(maxsize=4)
def catalog(folder):
    shots = load_shots(folder / "镜头.json")
    result = {shot["id"]: shot for shot in shots}
    if len(result) != len(shots):
        raise ValueError(f"{folder} 的镜头编号重复")
    return result


def local_file(root, name):
    root = root.resolve()
    if Path(name).is_absolute():
        raise ValueError("请指定相对路径")
    path = (root / name).resolve()
    if root not in path.parents:
        raise ValueError(f"路径超出素材目录 {name}")
    return path


def tone_strip(tone):
    if not tone:
        return ""
    dark, light = tone["dark"], tone["light"]
    if not (0 <= dark <= 100 and 0 <= light <= 100 and dark + light <= 100):
        raise ValueError("明暗占比需在 0 至 100 之间，合计不能超过 100")
    chips = []
    samples = tone["swatches"]
    points = tone.get("points")
    if points is not None:
        w, h = tone["preview"]
        if len(points) != len(samples) or not all(0 <= x < w and 0 <= y < h for x, y in points):
            raise ValueError("取样坐标应与每个色样对应且在预览范围内")
    for idx, (label, color) in enumerate(samples):
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
            raise ValueError("色样需使用六位十六进制色值")
        chip = f'<i style="background:{color}"></i>{escape(label)} <code>{color}</code>'
        if points is None:
            chips.append(f'<span>{chip}</span>')
        else:
            x, y = points[idx]
            chips.append(f'<button class="sample" data-x="{(x+.5)/w:.6f}" data-y="{(y+.5)/h:.6f}" aria-pressed="false">{chip}</button>')
    return f"""<div class="tone"><div class="scale"><strong>{escape(tone["label"])}</strong>
<span>深部 {dark:g}%</span><span>亮部 {light:g}%</span></div>
<div class="bar" aria-hidden="true"><i style="width:{dark:g}%"></i><i style="width:{light:g}%"></i></div>
<div class="swatches">{''.join(chips)}</div></div>"""


def picture(src, title, description, *, badge="", tone=None):
    if not src:
        raise ValueError(f"{title} 缺少图片")
    caption = escape(title)
    return f"""<figure><button class="photo" aria-label="放大{caption}">
<img alt="{caption}" loading="lazy" src="{escape(src)}"></button>
<figcaption><b>{caption}</b> {badge}{tone_strip(tone)}<p>{escape(description)}</p></figcaption></figure>"""


def words(label, prompt):
    return f"""<div><h3>{escape(label)}</h3><p>{escape(prompt)}</p>
<button class="copy">复制这条提示词</button></div>"""


def reference(folder, name):
    ref = local_file(folder, name)
    mime = {".png":"png", ".jpg":"jpeg", ".jpeg":"jpeg", ".webp":"webp"}[ref.suffix.lower()]
    return f"data:image/{mime};base64," + b64encode(ref.read_bytes()).decode("ascii")


def study_reference(folder, ref, tone=None):
    if not ref.get("file"):
        raise ValueError("对照图需要本地图片的相对路径 file")
    return picture(reference(folder, ref["file"]), ref["label"], ref["note"], tone=tone)


def review_section(folder, i, row, study=False):
    shot = catalog(folder)[row["id"]]
    refs = row["refs"]
    if not 1 <= len(refs) <= 2:
        raise ValueError("评片需要一到两张参考图")
    if study:
        tones = row.get("tones", [None] * (len(refs) + 1))
        if len(tones) != len(refs) + 1:
            raise ValueError("明暗数据须按本批图、参考图的顺序逐图配对")
        images = picture(shot["image"], row["id"] + " · " + shot["title"],
                         row["seen"], badge=pick_badge(shot), tone=tones[0])
        images += "".join(study_reference(folder, ref, tone) for ref, tone in zip(refs, tones[1:]))
    else:
        images = "".join(study_reference(folder, ref) for ref in refs)
        images += picture(shot["image"], "试片 " + row["id"] + " · " + shot["title"],
                          row["seen"], badge=pick_badge(shot))
    original = shot.get("render") or shot["prompt"]
    layout = "frames" if len(refs) == 2 else "frames pair"
    return f"""<section id="s{i}"><h2><span>{escape(row['id'])}</span>{escape(row['headline'])}</h2>
<div class="{layout}">{images}</div>
<div class="reason"><p>{escape(row['cause'])}</p><p><b>下轮看什么　</b>{escape(row['check'])}</p></div>
<details><summary>原图实际用词</summary>{words(shot["title"], original)}</details>
<details><summary>优化稿 · 尚未出图</summary><div class="words">
{words("带原图返修", row["edit"])}{words("独立重拍", row["prompt"])}</div></details></section>"""


def section(folder, i, row):
    old = catalog(local_file(folder.parent, row["previous"]))[row.get("oldId", row["id"])]
    new = catalog(folder)[row["id"]]
    source = reference(folder, row["ref"])
    examples = (
        picture(source, "参考图 · " + row["label"], row["sourceNote"])
        + picture(old["image"], row["version"] + " · " + old["title"], row["oldNote"], badge=pick_badge(old))
        + picture(new["image"], "本轮 · " + new["title"], row["newNote"], badge=pick_badge(new))
    )
    raw = words(row["version"] + "使用的提示词", old.get("render") or old["prompt"])
    raw += words("本轮使用的提示词", new.get("render") or new["prompt"])
    return f"""<section id="s{i}"><h2><span>{i:02d}</span>{escape(row["headline"])}</h2>
<div class="frames">{examples}</div>
<details><summary>查看两次实际使用的提示词</summary><div class="words">{raw}</div></details>
<details><summary>复制本轮独立摄影提示词</summary>{words(new["title"], new["prompt"])}</details></section>"""


def render(manifest, data=None):
    if data is None:
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    manifest = manifest.resolve()
    rows = data["rows"]
    if not rows or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("需要一组有独立编号的镜头")
    review = data.get("mode") == "review"
    study = review and data.get("study") is True
    nav = "".join(f'<a href="#s{i}">{escape(r["id"]) if review else f"{i:02d}"} {escape(r["topic"])}</a>' for i, r in enumerate(rows, 1))
    body = "".join(review_section(manifest.parent, i, r, study) if review else section(manifest.parent, i, r)
                   for i, r in enumerate(rows, 1))
    guide = ""
    actions = ""
    footer = "每行依次展示参考图、旧版与本轮试片。点击图片放大，按 Esc 或点按照片关闭。展开后可查看实际出图用词，或复制独立摄影提示词。焦段与距离仅作为取景建议。"
    if review:
        actions = '<div class="batch"><button data-all>复制整组独立重拍词</button><span role="status"></span></div>'
        footer = "上方缩略图是同一批已有试片。各组末图为本轮试片，点击可放大，按 Esc 关闭。返修词配对应试片使用，独立重拍词可单独使用。两种优化稿都尚未出图。"
    if study:
        guide = '<div class="guide">'
        if data.get("wardrobe"):
            guide += '<a href="#wardrobe">查看穿搭参考 ↓</a>'
            cards = "".join(study_reference(manifest.parent, item) for item in data["wardrobe"])
            body += f'<aside id="wardrobe"><h2>穿搭参考</h2><div class="looks">{cards}</div></aside>'
        if any(row.get("tones") for row in rows):
            guide += ('<p>明暗条从左到右依次为深部（Y′ &lt; 64）、中间调、亮部（Y′ ≥ 192）。'
                      '占比来自预览图，仅供比较，不作为曝光目标。'
                      + escape(data.get("measurement", "")) + '</p>')
        guide += '</div>'
        footer = ("每组先看本轮试片，再看对照参考。点图放大，按 Esc 关闭。"
                  "返修词搭配原图使用，独立重拍词可单独使用。两种优化稿均未出图。")
    title = escape(data["title"])
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data: blob:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>半秒 · {title} · 镜头对照</title><style>{STYLE}{REVIEW_STYLE if review else ''}{STUDY_STYLE if study else ''}</style></head><body>
<header><strong>半秒　／　{title}</strong><span>{len(rows)} 组</span></header>
<h1>{escape(data["heading"])}</h1><p class="lede">{escape(data["intro"])}</p>{guide}
<nav>{nav}</nav>{actions}<main>{body}</main>
<footer>{footer}</footer>
<dialog><button autofocus>关闭</button><img alt="放大的照片"></dialog><script>{SCRIPT}{REVIEW_SCRIPT % ('first' if study else 'last') if review else ''}{STUDY_SCRIPT if study else ''}</script></body></html>"""


def main():
    parser = argparse.ArgumentParser(description="读取对照清单，生成可离线查看的镜头对照页")
    parser.add_argument("manifest", type=Path)
    manifest = parser.parse_args().manifest.resolve()
    try:
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
        dest = manifest.with_name("评片与优化.html" if data.get("mode") == "review" else "镜头对照.html")
        if dest.is_symlink() or dest == manifest:
            parser.error("请使用独立的清单与输出文件")
        dest.write_text(render(manifest, data), encoding="utf-8")
    except (ValueError, KeyError, OSError, TypeError) as err:
        parser.error(str(err))
    print(dest.name)

STYLE = """
*{box-sizing:border-box}
body{margin:auto;max-width:1536px;padding:clamp(20px,4.6vw,74px);color:#152131;background:#fcfbf7;font:16px/1.72 system-ui,sans-serif}
header{display:flex;justify-content:space-between;flex-wrap:wrap;align-items:center;border-top:2px solid;padding-top:15px;gap:12px;font-size:14px}
h1,h2,h3,figure,p{margin:0}h1{font-size:clamp(38px,5vw,80px);line-height:1.2;letter-spacing:-.045em;margin:40px 0 15px}h2{font-size:clamp(21px,2.2vw,35px);line-height:1.3;margin:22px 0}h2 span{font-weight:450;color:#a5471b;margin-right:.8em;font-variant-numeric:tabular-nums}
a{color:inherit;text-underline-offset:4px;text-decoration-color:#b4afa7}a:hover{color:#ab491c}
.lede{max-width:43em;font-size:clamp(17px,1.5vw,22px)}
nav{display:flex;gap:18px;flex-wrap:wrap;margin-top:28px}
section{margin-top:45px;border-top:1px solid #9c9d99;scroll-margin:20px}
.frames,.words{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:clamp(12px,2vw,32px)}
.words{grid-template-columns:repeat(2,minmax(0,1fr));margin:20px 0}
p{color:#475465}p,h3{margin-top:6px}figcaption{padding-top:12px}
button,summary{font:inherit;cursor:pointer;color:inherit}
.photo{padding:0;border:none;display:block;width:100%;background:#edede6;cursor:zoom-in}
img{display:block;width:100%;aspect-ratio:3/2;object-fit:contain}
summary{font-size:15px;display:list-item;font-weight:500}details{margin:18px 0;padding:12px 0;border-top:1px solid #d7d6cf}
.copy,dialog button{padding:7px 16px;border-radius:25px;background:#13263b;color:#fff;font-size:14px;border:none;margin:16px 0 0}
dialog{padding:0;max-width:95vw;border:0;background:none}dialog::backdrop{background:#0a0e16ed}
dialog button{position:fixed;top:8px;right:18px;background:white;color:#222}
dialog img{max-height:87vh;max-width:94vw;width:auto;aspect-ratio:auto;background:none}
footer{font-size:14px;border-top:1px solid #9c9d99;margin-top:30px;padding-top:16px;color:#5a6270}
@media(max-width:810px){.words,.frames{grid-template-columns:1fr;gap:24px}h1{font-size:34px}nav{gap:12px}figcaption{padding-top:7px}.photo{max-height:60vh}img{max-height:60vh}h2 span{margin-right:.4em}}

.frames figure:last-of-type b{color:#0a604c}
.pick {display:inline-block; padding:3px 10px; border-radius:15px; font:600 13px/1.55 system-ui,sans-serif; background:#e7f1ed; color:#155144}
.pick.best {background:#ffeaa7; color:#603b07}
details + details {margin-top:-13px}
details p{white-space:pre-wrap;max-width:53em}
details[open]{padding-bottom:20px}
nav a{white-space:nowrap}
@media(max-width:480px){nav{display:grid;grid-template-columns:1fr 1fr}}
"""

SCRIPT = r"""
const d=document.querySelector('dialog'),big=d.querySelector('img')
document.querySelectorAll('.photo').forEach(b=>b.onclick=()=>{big.src=b.querySelector("img").src;big.alt=b.querySelector("img").alt;d.showModal()})
d.onclick=()=>d.close()
document.querySelectorAll('.copy').forEach(b=>b.onclick=async()=>{const p=b.previousElementSibling;try{await navigator.clipboard.writeText(p.textContent);b.textContent='已复制'}catch{const r=document.createRange();r.selectNodeContents(p);const s=getSelection();s.removeAllRanges();s.addRange(r);b.textContent='已选中，请手动复制'}setTimeout(()=>b.textContent='复制这条提示词',1800)})
"""


REVIEW_STYLE = """
nav{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}
nav a{font-weight:600;font-size:14px}
nav img{margin-bottom:9px}
.batch{display:flex;flex-wrap:wrap;align-items:center;gap:12px;margin:16px 0;font-size:14px}
.batch button{padding:8px 15px;background:#153c37;color:white;border:0;border-radius:6px}
.batch textarea{width:100%;min-height:12em}
.reason{margin:20px 0 0;padding:12px 18px;background:#ecf2ed;border-left:3px solid #26604c}
.reason p{margin:0;color:#22443d}
@media(min-width:811px){.frames.pair{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:720px){nav{grid-template-columns:repeat(2,minmax(0,1fr))}nav a{white-space:normal}}
"""

STUDY_STYLE = """
.guide{display:flex;align-items:baseline;flex-wrap:wrap;gap:8px 24px;margin-top:20px}
.guide a{font-weight:600;color:#0a604c}.guide p{font-size:14px;max-width:48em}
nav a{white-space:normal}
.frames figure:last-of-type b{color:inherit}.frames figure:first-of-type b{color:#0a604c}
.frames figcaption>b{display:inline-block;line-height:1.8}
.tone{margin:12px 0 14px;font-size:13px;font-variant-numeric:tabular-nums;color:#475465}
.scale,.swatches,.swatches span,.bar{display:flex;align-items:center}
.scale,.swatches{flex-wrap:wrap;gap:5px 16px}
.scale strong{margin-right:auto;font-weight:550;color:#233646}
.bar{height:8px;justify-content:space-between;overflow:hidden;background:#a5aaab;border-radius:2px;margin:5px 0 9px}
.bar i{height:100%;background:#26343e}.bar i+i{background:#f6f4eb;box-shadow:inset 0 0 0 1px #d9d7cd}
.swatches span{gap:6px}.swatches i{width:19px;height:19px;border:1px solid #0001;border-radius:3px}
.swatches code{font-size:12px;color:#5f6970}
.sample{display:flex;align-items:center;gap:6px;background:none;color:inherit;border:0;padding:3px 0}
.sample:hover,.sample[aria-pressed=true]{text-decoration:underline;text-underline-offset:4px}
.photo{position:relative}
.spot{position:absolute;pointer-events:none;transform:translate(-50%,-50%);width:16px;height:16px;border:2px solid white;box-shadow:0 0 0 1px #172c35,inset 0 0 0 1px #172c35;border-radius:50%}
#wardrobe{border-top:1px solid #9c9d99;margin-top:54px;scroll-margin-top:20px}
.looks{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:26px clamp(12px,1.5vw,24px)}
.looks img{aspect-ratio:3/4}.looks figcaption{font-size:15px}.looks p{line-height:1.55}
@media(max-width:1050px){.looks{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:720px){.looks{grid-template-columns:repeat(2,minmax(0,1fr))}.looks figcaption{font-size:14px}}
"""

STUDY_SCRIPT = r"""
function showSample(button) {
 const photo=button.closest('figure').querySelector('.photo'), img=photo.querySelector('img')
 if(!img.naturalWidth) return
 const dot=document.createElement('span')
 dot.className='spot'
 const rect=img.getBoundingClientRect()
 const scale=Math.min(rect.width/img.naturalWidth,rect.height/img.naturalHeight)
 dot.style.left=(rect.width/2+(button.dataset.x-.5)*img.naturalWidth*scale)+'px'
 dot.style.top=(rect.height/2+(button.dataset.y-.5)*img.naturalHeight*scale)+'px'
 photo.querySelector('.spot')?.remove()
 photo.append(dot)
}
document.querySelectorAll('.sample').forEach(b=>b.onclick=()=>{
 const selected=b.getAttribute('aria-pressed')==='true', fig=b.closest('figure')
 fig.querySelector('.spot')?.remove()
 fig.querySelectorAll('.sample').forEach(x=>x.setAttribute('aria-pressed','false'))
 if(!selected){b.setAttribute('aria-pressed','true');showSample(b)}
})
window.addEventListener('resize',()=>document.querySelectorAll('.sample[aria-pressed=true]').forEach(showSample))
"""


REVIEW_SCRIPT = r"""
const sections = Array.from(document.querySelectorAll('main section'))
sections.forEach((s,i)=>{
 const photo=s.querySelector('figure:%s-child img').cloneNode()
 photo.alt=''
 document.querySelectorAll('nav a')[i].prepend(photo)
})
document.querySelector('[data-all]').onclick=async e=>{
 const batch=e.currentTarget.parentElement
 const text=sections.map(s=>s.querySelector('.words div:last-child p').textContent).join('\n\n')
 batch.querySelector('textarea')?.remove()
 try{
   await navigator.clipboard.writeText(text)
   batch.querySelector('span').textContent='已复制 '+sections.length+' 条独立重拍词'
 }catch{
   const field=document.createElement('textarea')
   field.value=text
   field.setAttribute('aria-label','整组独立重拍词')
   batch.append(field)
   field.select()
   batch.querySelector('span').textContent='已选中文字，请手动复制'
 }
}
"""


if __name__ == "__main__":
    main()
