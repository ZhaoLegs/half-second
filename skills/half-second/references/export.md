# 离线镜头页与批次

## 本机基准与批次

`scripts/photo_profile.py` 只从当前用户的 `~/.config/half-second/profile.json` 读取已配置的本机资料。配置可链接到个人项目，`root` 相对配置原件所在目录。程序核对原图摘要和参考限制。没有个人配置时使用包内规则。切换目录不读取新目录里同名配置。明确只测包内版本时，以下命令均附 `--standalone`。

- `guides` 中的路径只用于读资料。相对链接以对应文档所在目录为准。所有新批次写在当前工作项目，禁止把个人素材、配置、历史批次或绝对路径复制到公共包。当前项目若为共享仓库，个人资料和调用记录只在本机私有工作目录保存。
- 每张在 `reference_plan` 记实际查看的图号、借用部位与本镜头变化。参考清单的 `local` 只供本地查看。`conditional` 仍须按用户授权和工具能力判断。独立参考不可用时按文字新拍，写明原因。不能用编辑旧图冒充新拍。
- 新批次写好 `镜头.json` 后，运行 `python3 -B <技能目录>/scripts/photo_profile.py --record <批次目录>`，只首次创建 `摄影基准.json`，记录入口、规则与机身模型摘要。核对初稿和出图后均运行同脚本的 `--check <批次目录>`，同时检查个人和当前批次上级目录的限制表。历史批次不回填。若摘要变化，先核对实际版本，保留旧记录。
- 另按[肤质参照与广告验收](shot-reading.md#肤质参照与广告验收)运行 `brief_check.py <批次目录> --texture`，实发后检查每镜原词、附件顺序与用途。再运行 `quality.py <批次目录> --require-hardware --check` 并目检。基准相同只表明规则和可用资料一致，实际附件、生成参数与观感须分别对照。

### 外部原图核对

本包不附图库。未配置时，直接按文字或本次获准的图片工作，说明实际来源。使用个人原图库时，配置中的 `guides.entry` 和 `guides.composition` 指向本地手册，`exclusions` 指向限制表（无记录时内容为 `{}`）。路径都相对 `root`。每个 `references` 条目以图号为键，含 `path`、文件的 `sha256`、`use`（本地查看填 `local`，另行确认可用范围填 `conditional`）。只登记已核实的外部原图。可用顶层 `archive_sha256` 数组单列历史生成图摘要，改名副本也按内容核对。

以下为可选的个人配置示例。将手册、限制表和原图放在配置文件旁，替换文件名和摘要。可用 `shasum -a 256 window.jpg` 取得摘要第一列。运行 `python3 -B scripts/photo_profile.py` 核对本机清单，该输出包含本地路径，请保留在本机。

```json
{
  "profile": "personal",
  "root": ".",
  "guides": {"entry": "guide.md", "composition": "composition.md"},
  "exclusions": "limits.json",
  "references": {
    "F01": {"path": "window.jpg", "sha256": "替换为该原图的 64 位十六进制摘要", "use": "local"}
  }
}
```

有本机原图依据的新批次在 `批次.json` 写 `"require_original_refs":true`。在 `镜头.json` 给每镜写入以下字段，图号按实际查阅替换。动作相符才在 `original_refs` 增加 `gesture`。采用本地肤质图时，`skin_reference.source` 填 `light` 的图号。仅通过个人配置查阅的图片不要写进实传附件。

```json
{
  "original_refs": {"composition": "F01", "light": "F02"},
  "reference_plan": "F01 看两肘与画边的距离，F02 看侧颊转暗的位置。"
}
```

登记时校验原图和分工。成片与对应原图并排目检后，在本镜的 `reference_review` 对象中逐项记录图号和可见差异，例如 `{"composition":"F01 两肘都在画内，本镜近肘贴边","light":"F02 耳前更暗，本镜补光偏多","next":"机位后退，收窄补光"}`。再运行 `python3 -B scripts/photo_profile.py --check 批次目录 --review`。检查只核对记录和文件，不能证明图片的拍摄来源或代替看图。

点名的旧作同人续拍在 `identity_request` 记录用户要求，`reference_roles` 中对应附件只标「身份」。明确编辑原片写 `capture: "edit"`，仍须遵守仅供本地查看的限制。旧批次不补写未使用的来源。

## 离线导出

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

新广告在 `--init` 前给 `批次.json` 写入 `"require_scene_review": true`、`"require_ad_impact": true`、`"require_texture_review": true` 和 `"require_hardware": true`。场景复核的新清单默认包括独立的广告视觉冲击力。非广告可设 `require_ad_impact` 为 `false`。质感两项通过 `require_texture_review` 单独开启。既有清单保留原判断，显式开启新项后需重新看图补录。详见[评片依据](shot-reading.md#肤质参照与广告验收)。

```bash
python3 -B "$skill/scripts/quality.py" "提示词/候车室" --init --require-hardware
```

收到组图反馈先按展示顺序核对编号与场景，未点评的维度不替用户打分。可按[姿态复核](pose-checks.md)检查肩肘腕。打开照片，按编号填写 `验收.json`。在 `checks` 中填写「通过」「需修」「待核」或适用项允许的「不适用」。在 `skin` 记录肤质观察，在 `note` 记录判断依据，在 `fix` 写需要修正的动作或画面。原词、构图、色调和胡茬各有独立的 `status` 与 `note`。原词用「符合」「偏差」「需修」「待核」，构图和色调用「通过」「需修」「待核」，胡茬还允许「不适用」。

开启场景复核后，逐张查看照片，在 `验收.json` 的 `rows.编号.first` 或 `rows.编号.current` 中填写 `scene_review`，与 `checks` 同层。同一张图只登记一次。下面用岸边拍照举例。

```json
{
  "scene_review": {
    "use": {"status": "通过", "note": "双眼看取景屏，后摄对准前方跃出水面的鱼。"},
    "support": {"status": "通过", "note": "人坐在石阶上，双肩放松，两肘松弯，手腕顺接前臂，双手分握短边。"},
    "face_light": {"status": "通过", "note": "侧光落在近眼下方和颧骨，能看清眼角笑纹。"},
    "ad_impact": {"status": "通过", "note": "缩图先见橘色袖口托着的横机，沿双臂读到笑眼。画角短促的水花交代按下快门的时机。"},
    "skin_response": {"status": "通过", "note": "笑意带起下眼睑，眼下一道短影衬出颧面的小块亮光，脸颊比鼻侧略红。"},
    "phone_finish": {"status": "通过", "note": "银框反出窄条天光，机背漫反光更柔，暗镜片留一小块水色，指缘贴合处有短影。"}
  }
}
```

按实际用途写出手机朝向、视线和动作的关系。拍照时另查目标是否在后摄前方。沿肩、肘、腕找到承重点，再看面光落在哪里、表情是否可读。

质感先把成片和选片中的脸放到相近大小，再回原尺寸看可见细节。`skin_response` 记录表情怎样改变眼颊起伏、局部肤色与光泽，单写干爽或有毛孔不足以判断。`phone_finish` 看可见材质的反光、接触影和现场是否吻合。只露正面就看玻璃和银边。硬件来源核验与材质观感分开判断。

各项适用时均须「通过」。人物面部或手机确实不入画时，相应质感项可记「不适用」并说明原因。看不清就留「待核」，漏填同样待核。除「待核」外各项均须有自己的 `note`，有「需修」还要在同一份验收记录的 `fix` 写改法。脚本只核对记录，不按字数或画面自动打分。

```bash
python3 -B "$skill/scripts/quality.py" "提示词/候车室" --check --require-hardware
python3 -B "$skill/scripts/workflow.py"
```

脚本对照文件的 SHA-256 摘要和人工记录。照片被替换后，旧结论失效。检查全部通过时退出码为 0，仍需核对或返修时为 1，参数或数据有误时为 2。工作流把首轮和当前版分开统计。
