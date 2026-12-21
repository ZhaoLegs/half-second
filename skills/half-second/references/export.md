# 离线镜头页与批次

脚本使用 Python 3 标准库。以下命令假设当前目录是工作项目，技能已全局安装。若是项目安装，把第一行的 `$HOME` 改为 `$PWD`。

```bash
skill="$HOME/.agents/skills/half-second"
mkdir -p "提示词/候车室"
```

## 导出镜头页

在新批次的 `提示词/候车室/镜头.json` 保存一个数组。每个镜头都要有唯一编号。只有生成完成的镜头才添加 `image`，值为相对批次目录的本地图片路径，支持 PNG、JPEG、WebP。实际出图词与独立摄影词不同时，额外记录 `render`。

```json
[
  {
    "id": "S01",
    "brief": "出发前",
    "title": "候车室的最后一页",
    "ratio": "3:2",
    "prompt": "横幅中景，从左肩后拍。靠窗的乘客左肘搭着扶手，左手斜握一部浅银色手机，看到电子书的最后一页。左拇指贴边，右手留在帆布袋上。窗光落在纸质车票上，屏幕朝乘客，玻璃里映出一线天光。"
  }
]
```

```bash
python3 -B "$skill/scripts/render_sheet.py" "提示词/候车室/镜头.json" "提示词/候车室/镜头.html"
python3 -B "$skill/scripts/workflow.py"
```

打开生成的 HTML 即可选配色、复制提示词和写返修要求。页面不会自行请求图像服务。工作流脚本默认只读，在当前工作项目执行时加上 `--write` 可生成或更新 `提示词/工作流.json`。可选的 `批次.json` 记录 `batch`、`mode`、`version`、`previous`、`count`、`ratio` 和 `stage`。阶段按实际进度填写「写词」「已出图」「已评片」「已对照」或「已选片」。

## 评片与返修

评片前先让镜头记录中的 `image` 指向实际照片。把有权使用的参考图放入同一批次。例如下面的 `评片.json` 需要一张名为 `参考.jpg` 的参考图。

```json
{
  "mode": "review", "title": "候车室", "heading": "握姿", "intro": "比较前臂与扶手的关系。",
  "rows": [{
    "id": "S01", "topic": "手腕", "headline": "让手腕放松",
    "refs": [{"file": "参考.jpg", "label": "支撑", "note": "肘部有落点。"}],
    "seen": "手腕偏折。", "cause": "前臂悬空。", "check": "拇指放松后仍能承重。",
    "edit": "只调整手肘与扶手的接触。", "prompt": "侧后方中景，乘客左肘轻靠扶手，手机朝向本人。"
  }]
}
```

```bash
python3 -B "$skill/scripts/render_comparison.py" "提示词/候车室/评片.json"
```

有新成片后新建同级批次 `候车室-v2`，保留初稿。准备新版镜头清单、图片和参考图。在新版的 `对照.json` 中保留上例的 title、heading、intro，去掉 mode。每行改用以下结构，previous 是同级旧批次目录名。

```json
{"id":"S01","topic":"手腕","headline":"两次握姿","previous":"候车室","version":"初稿","ref":"参考.jpg","label":"支点","sourceNote":"前臂有支撑。","oldNote":"手腕偏折。","newNote":"手肘已经落稳。"}
```

```bash
python3 -B "$skill/scripts/render_comparison.py" "提示词/候车室-v2/对照.json"
```

脚本会把照片嵌入 HTML。导出新版本时选择不同的输出目录或文件名，避免替换已有交付文件。

## 记录逐张验收结果

新批次的 `批次.json` 写入 `"profile": "half-second"` 和 `"require_hardware": true`。每张有可见手机的成片保留完整的 `fit` 输出。将建模源存入批次的 `机身模型/phone_model.py`。在 `镜头.json` 的每条记录中填好下列字段，将摘要换成实际 `render.json` 的值。只有画面完全没有手机时才填 `"visible_face": "none"`。

```json
{
  "capture": "fresh",
  "render_references": [],
  "visible_face": "back",
  "base": "底片/S01.png",
  "image": "三维/S01/composite.png",
  "studio": {"directory": "三维/S01", "model_sha256": "实际文件的64位十六进制摘要"}
}
```

从零生成的新镜头填 `"capture": "fresh"`。`base` 指本轮生成后交给三维工作台的底片，不能用旧图替代。仅当实际生成未传入任何图片时才填 `"render_references": []`，有附件如实记录。局部编辑不填 fresh。旧记录继续按原字段识别，不能靠补写标记证明生成来源。

新建一次验收记录。只有确认是未经返修的首轮原片时才加 `--first`。既有的 `验收.json` 会保留。

```bash
python3 -B "$skill/scripts/quality.py" "提示词/候车室" --init --require-hardware
```

收到组图反馈先按展示顺序核对编号与场景，未点评的维度不替用户打分。可按[姿态复核](pose-checks.md)检查肩肘腕。打开照片，按编号填写 `验收.json`。在 `checks` 中填写「通过」「需修」「待核」或适用项允许的「不适用」。在 `skin` 记录肤质观察，在 `note` 记录判断依据，在 `fix` 写需要修正的动作或画面。原词、构图、色调和胡茬各有独立的 `status` 与 `note`。原词用「符合」「偏差」「需修」「待核」，构图和色调用「通过」「需修」「待核」，胡茬还允许「不适用」。

```bash
python3 -B "$skill/scripts/quality.py" "提示词/候车室" --check --require-hardware
python3 -B "$skill/scripts/workflow.py"
```

脚本对照文件的 SHA-256 摘要和人工记录。照片被替换后，旧结论失效。检查全部通过时退出码为 0，仍需核对或返修时为 1，参数或数据有误时为 2。工作流把首轮和当前版分开统计。
