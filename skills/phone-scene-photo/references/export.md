# 离线镜头页与批次

脚本使用 Python 3 标准库。以下命令假设当前目录是工作项目，技能已全局安装。若是项目安装，把第一行的 `$HOME` 改为 `$PWD`。

```bash
skill="$HOME/.agents/skills/phone-scene-photo"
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
