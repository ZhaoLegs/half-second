# 动作与视线复核

在工作项目根目录执行。下例使用全局安装的半秒，项目安装时把 `$HOME` 换成 `$PWD`。文字检查只用 Python 标准库。照片检测可选，单独运行。

## 先核对摄影词

把下面的镜头列表保存为 `batch/镜头.json`。每条优先读取 `render`，为空时读取 `prompt`。

```json
[
  {
    "id": "A1",
    "prompt": "中景，年轻东亚女性靠在阳台栏杆边，右手竖握手机向前送，眼睛看屏幕，刚笑着说出第一个字。机背入镜。",
    "visible_face": "back",
    "action_plan": {
      "trigger": "收到朋友的语音",
      "owner": "右手持机，左手搭栏杆",
      "support": "机底落在右手小指上",
      "gaze": "看向屏幕上的录音键",
      "moment": "笑着说出第一个字",
      "visible": "back"
    }
  }
]
```

```sh
skill="$HOME/.agents/skills/half-second"
python3 "$skill/scripts/brief_check.py" batch --young-asian --light-materials
python3 "$skill/scripts/action_check.py" batch --look
```

- `brief_check.py` 默认查缺词。简报要求年轻亚洲人物或浅色用材时，分别启用对应选项。
- `action_check.py` 提醒左右手冲突、连续动作和机身可见面矛盾。`--look` 按分镜列出看原图时的检查点。规则基于中文关键词，可能误报或漏报。
- `action_plan` 可整项省略。使用时填齐示例中的六项，按摄影师所见填正面 `front` 或背面 `back`。只见薄边时省略分镜并填 `visible_face: "edge"`。
- 附件字段可省略。仅对 `render_references` 中实际传入的路径按原字符串匹配 `reference_faces`。可填 `front`、`back` 或 `edge`。脚本不打开附件，也不根据文件名猜测。

## 可选的本地照片测量

准备好 uv 和自己的照片。首次使用运行第一行。它只下载 Google MediaPipe 的 [Pose Landmarker Full](https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task) 和 [Face Landmarker](https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task)，校验 SHA-256 后才写入缓存。第二行让 uv 按脚本声明安装 Python 3.11 依赖，并在本地检测。模型未随项目分发。

```sh
skill="$HOME/.agents/skills/half-second"
python3 "$skill/scripts/pose_face.py" --prepare
uv run --python 3.11 "$skill/scripts/pose_face.py" --batch batch --output batch/姿态复核.json
```

两条命令均可用 `--models 目录` 指定同一缓存。检测时重新校验模型，缺少模型或校验失败时停止。照片不会上传。输出只新建，已有文件请另选名称。批次按 `镜头.json` 的编号定位成片，缺少成片路径时再找本轮底片。没有清单时读取 `A*-*.png`。单张可换成 `--sources batch/A1-photo.png`。有同伴、倒影或局部入镜时可加 `--review-multi A1`。

查看每张照片的 `warnings`、`original` 和 `stability`。像素坐标从左上角向右、向下增加，左右手按人物自身区分。脚本额外做两次留边复测，标出低可见度、画外、漏检或漂移。多人时首个身体和首张脸可能属于不同人。虹膜相对眼角的位置无法确定视线目标。请回到原图核对肩肘腕连接、手指承重和眼神，稳定的检测结果也可能误认遮挡。

## 手臂比例只作复核提示

看 `arm_projection` 左右两侧。分子是肘到腕，分母是肩到肘，均为画面上的投影长度。原图和两次留边复测都稳定且比值均达到 1.65 时标记 `review`。这是帮助筛图的经验值，无法据此测量真实臂长。多人、低置信度、贴边、画外、漂移或投影过短时标记 `uncertain`，回原图目检。`measured` 也不表示通过。

只在批次内的 `姿态复核.json` 与验收照片编号和 SHA-256 相符时，`quality.py` 才会附上前臂偏长提示。复核时对照另一臂、肘尖、镜头距离和手与手机的缩放关系，按[动作与机位](actions.md)判断。人工结论与三维验收独立保留。
