# 半秒 · Half Second

抓住风经过的半秒。

半秒是一款手机生活摄影 Skill。用一句话描述场景，生成中文摄影提示词、规划系列分镜，或对着成片检查手势、机位和屏幕朝向。

## 安装到 Codex

仓库已转为私有。请使用有仓库访问权限的 GitHub 账号下载，或从项目维护者处获取安装包。已安装的用户可以继续用 `$phone-scene-photo` 调用。

[下载最新安装包](https://github.com/ZhaoLegs/half-second/releases/latest/download/phone-scene-photo.zip) · [查看版本说明](https://github.com/ZhaoLegs/half-second/releases/latest)

手动安装时，把 ZIP 解压得到的 `phone-scene-photo` 文件夹放入项目的 `.agents/skills/` 下，确认里面直接包含 `SKILL.md`。

也可以使用命令行。电脑装好 Node.js 和 Git，确认 Git 能访问本仓库后，在终端运行下面这行。它通过 [Skills CLI](https://github.com/vercel-labs/skills) 为当前用户安装，多个项目都能调用。

```bash
npx -y skills add ZhaoLegs/half-second -a codex -g -y
```

只想在当前项目使用时去掉 `-g`。安装后在新对话里输入 `$phone-scene-photo`，接着写你的需求。

## 生图与选角

在 ChatGPT 中生成或编辑图片时，技能默认选用 **GPT Image 2.6**。能否指定模型取决于当前工具。无法选型或核实时会说明情况。离线页面只组装指令，不能切换模型。

同系列的不同场景默认换模特，光色和服装配色保持一致。需要同一人时说明「全组同一位模特」。评片会检查人物的重心、眼神和表情，以及是否弯腰追着手机看。

## 试一下

| 想做什么 | 可以这样说 |
| --- | --- |
| 写一条词 | `$phone-scene-photo 在候车室里翻到电子书最后一页，只要词。` |
| 拍同系列 | `$phone-scene-photo 随机生成 4 张校园主题照片，都用横幅 3:2 中景，统一光色。` |
| 预演握姿 | `$phone-scene-photo 先用三维模型对比竖拍和横拍的握姿，保留透明图层。` |
| 检查手势 | `$phone-scene-photo 看这张图，检查拇指位置和手腕朝向，先只点评。` |
| 局部修改 | `$phone-scene-photo 保留机位和人物，只改第二张的握法，给我返修词。` |

**每次出图后自动附上可复制的中文提示词。** 单张一条，多张按编号对应。返修时分开给独立重拍词和需要原图的编辑指令。明确只要图时省略文字。

单句文案默认只给场景和文字。明确要求出图，或说「随机来一组」时，技能会调用当前环境提供的图像工具。工具不可用时可以继续写词和评图。

## 包含什么

- [17 个原创分镜](skills/phone-scene-photo/references/scene-actions.json)与[动作和机位指南](skills/phone-scene-photo/references/actions.md)帮助安排人物、持机手和视线。随机组照优先语音、视频交流和拍照。
- [姿态与分镜检查](skills/phone-scene-photo/references/pose-checks.md)可核对文字中的左右手和机身朝向。按需下载 MediaPipe 模型后，可在本地提取二维肩肘腕与眼部关键点。遮挡和视线落点仍需看原图判断。
- [三维工作台](skills/phone-scene-photo/references/studio.md)可渲染银色手机道具、预演六种握姿、拟合透视和编辑手指遮挡。模型按摄影需要近似建模，普通出图不会自动合成。
- [摄影母提示词](skills/phone-scene-photo/references/master-prompt.txt)和[四组配色](skills/phone-scene-photo/references/palettes.json)可单独阅读和修改。
- [离线工具](skills/phone-scene-photo/references/export.md)用 Python 3 标准库导出镜头页、评片页、版本对照和批次索引，分别统计首轮原片和返修稿的人工验收结果。

仓库仅含文字与代码。你可以提供自己的参考照片、设备型号或界面素材。导出的 HTML 会内嵌你选择的照片，分享前请检查内容。

## 本地试用与测试

从仓库根目录运行下面的命令。第一行会输出三条 JSON 分镜。固定随机种子可以重复抽取同一组分镜。加 `--skip rooftop lantern` 可排除指定编号。第二行运行测试，缺少可选依赖时会跳过对应项目。

```bash
python3 -B skills/phone-scene-photo/scripts/pick_scenes.py --count 3 --seed 7
python3 -B -m unittest discover -s skills/phone-scene-photo/scripts/tests
```

三维工作台和照片检测分别使用独立的 Python 3.11 环境，具体命令见上方指南。要一并测试三维渲染和透视拟合，可用 uv 运行下列命令。

```bash
uv run --python 3.11 --with 'bpy==4.3.0' --with 'numpy<2' --with 'scipy>=1.11,<1.18' python -B -m unittest discover -s skills/phone-scene-photo/scripts/tests
```

代码与随附文档采用 [MIT 许可](LICENSE)。
