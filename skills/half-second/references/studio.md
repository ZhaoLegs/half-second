# 三维手机与握姿预演

在工作项目根目录执行。下例使用全局安装的半秒，项目安装时把 `$HOME` 换成 `$PWD`。以下示例用 uv 在独立的 Python 3.11 环境里运行，首次运行会安装脚本声明的依赖。每次输出选一个新目录。照片和生成的工作台页面请保存在仓库外，页面内嵌原片与图层。

## 在同系列里复用机身

只要照片中手机可见，无论批次交付还是对话直接交付，都必须用同一份银色 18 Pro 三维模型逐张拟合、渲染与合成，不能把底片当作成片交付。建模文件默认是 `scripts/phone_model.py` 参数化银色 18 Pro 摄影道具，未导入厂商模型；若指定模型不可用或外观存疑，停止交付并说明原因，不擅自换机。先将同一份源文件存入批次的 `机身模型/phone_model.py`。透视、光照和手指遮挡按每张底片重新测量。若原片镜头排错，须覆盖错误区域，勿按错误的镜头位置标定。上次的相机角度和手指轮廓只适用于原来那张照片。

交付时用 `fit` 自动导出完整记录，手工调整过的遮挡参数可传回 `fit` 重新渲染。检查 `render.json` 中的 `model_sha256` 与归档一致，`pose` 和 `screen_sha256` 均为空。检查 `check.json` 中的原片、渲染层和成片摘要。逐张目检机身、指尖、相机台及环境反射，按[验收步骤](export.md)核对。模型演示或换屏实验不计入成片。

## 先看机身和手势

```sh
skill="$HOME/.agents/skills/half-second"
uv run --python 3.11 "$skill/scripts/phone_studio.py" model --out ~/phone-demo/model
uv run --python 3.11 "$skill/scripts/phone_studio.py" grip landscape --out ~/phone-demo/grip
```

打开 `phone.png` 看透明图层，用 Blender 编辑 `phone.blend`。机身是参数化摄影道具，外廓约 71.9 × 150 × 8.75 毫米（长边约 15 厘米、短边约 7.2 厘米，短边接近手掌宽度）。竖放机背朝镜头时，相机台左侧两颗镜头上下排列、第三颗在右侧居中，右侧上为闪光灯、下为深色传感器；机顶朝画面右横放时，相机台沿右端贯穿短边，上部两颗镜头左右并排、第三颗在下方居中呈三角形，下部为深色传感器（左）和闪光灯（右）。给 `model` 加 `--front` 看黑色正面，或用 `--screen ~/phone-demo/screen.png` 贴自己的竖屏界面。

把 `landscape` 换成 `read`、`voice`、`shutter`、`call`、`share` 可预演读屏、语音、竖拍、通话、分享。`all` 输出全部六种。每只手用 21 个点表示，肩肘位置和视线仍需看原片判断。

## 在自己的照片上对位

把按显示方向保存的 sRGB PNG 放在 `~/phone-demo/photo.png`。下面的 `~/phone-demo/placement.json` 示例按 1536 × 1024 画幅编写。原点在左上角，按实际照片改机身中心 `center` 和相机主点 `principal` 的像素坐标。`rotation` 是 X、Y、Z 角度，零度时机背朝向镜头。`scale` 表示机身中心每毫米对应的像素数，`distance` 为相机深度，单位毫米。

```json
{
  "center": [800, 520], "rotation": [-8, 24, -12], "scale": 2,
  "distance": 800, "principal": [768, 512], "protect": ""
}
```

```sh
skill="$HOME/.agents/skills/half-second"
uv run --python 3.11 "$skill/scripts/phone_studio.py" fit ~/phone-demo/photo.png ~/phone-demo/placement.json --manual --out ~/phone-demo/fit
```

打开输出目录下的 `studio.html`，在「手指遮挡」里沿每根手指轮廓点选并闭合，切回「试合成」核对机边、镜头和指尖，导出 PNG 与参数。空的 `protect` 表示初始无遮挡。改变角度、比例或离轴机身位置后用新参数重新运行 `fit`。

只调整遮挡、亮度和模糊时，可把导出的参数存为 `updated.json`，复用同目录保有 `render.json` 的图层。去掉 `--manual` 后，检测到 Chrome 或 Chromium 时会自动导出合成图。

```sh
skill="$HOME/.agents/skills/half-second"
python3 -B "$skill/scripts/phone_studio.py" compose ~/phone-demo/photo.png ~/phone-demo/updated.json ~/phone-demo/fit/phone.png --manual --out ~/phone-demo/review
```

## 按实测点拟合透视

机背朝向镜头时，可根据照片标记拟合位置。以下 `measurements.json` 用合成坐标演示格式。用原图像素替换测点，填入焦距像素值 `focal_px` 和初始姿态。标记至少三处，包含一个镜头。竖直机背的三个镜头依次为左上、左下、右侧。至少在两条可见直边取点，避开圆角和按键。

```json
{
  "initial": {"center": [800, 520], "rotation": [-5, 20, -10], "scale": 2},
  "focal_px": 1600,
  "marks": {
    "lens1": [795.03, 389.85], "lens2": [787.09, 427.26],
    "lens3": [822.98, 418.36], "flash": [868.90, 413.15]
  },
  "edges": {
    "left": [[729.31, 522.27], [737.79, 482.98]],
    "right": [[867.97, 517.86], [860.18, 556.14]],
    "top": [[814.87, 370.40], [849.15, 381.47]],
    "bottom": [[784.20, 671.13], [748.56, 662.80]]
  }
}
```

```sh
skill="$HOME/.agents/skills/half-second"
uv run --python 3.11 "$skill/scripts/calibrate.py" ~/phone-demo/photo.png ~/phone-demo/measurements.json --out ~/phone-demo/calibration
python3 -B "$skill/scripts/scale_check.py" --span 800 370 800 670 1536 1024
```

查看 `projection.json` 中标记和边缘误差，再把拟合出的 `placement.json` 交给 `fit`。单独运行 `scale_check.py` 只需标准库。`--span` 测两点在画面中的跨度，`--corners` 检查近似正视的长宽比，`--face` 在有实测面部尺寸和两处深度时估算透视放大。运行 `--help` 可查看参数顺序。
