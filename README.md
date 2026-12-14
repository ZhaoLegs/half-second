# 手机场景摄影 · phone-scene-photo

把一句生活场景写成可直接使用的中文摄影提示词。可以规划一组同风格的镜头，也可以对着成片检查手势、机位和屏幕朝向。

## 安装到 Codex

电脑装好 Node.js 和 Git 后，在终端运行下面这行。它通过 [Skills CLI](https://github.com/vercel-labs/skills) 为当前用户安装，多个项目都能调用。

```bash
npx -y skills add ZhaoLegs/phone-scene-photo -a codex -g -y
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
| 检查手势 | `$phone-scene-photo 看这张图，检查拇指位置和手腕朝向，先只点评。` |
| 局部修改 | `$phone-scene-photo 保留机位和人物，只改第二张的握法，给我返修词。` |

**每次出图后自动附上可复制的中文提示词。** 单张一条，多张按编号对应。返修时分开给独立重拍词和需要原图的编辑指令。明确只要图时省略文字。

单句文案默认只给场景和文字。明确要求出图，或说「随机来一组」时，技能会调用当前环境提供的图像工具。工具不可用时可以继续写词和评图。

## 包含什么

- [16 种动作与拍摄角度](skills/phone-scene-photo/references/actions.md)涵盖单手读屏、输入、语音、共看和双手离开手机等情形。
- [摄影母提示词](skills/phone-scene-photo/references/master-prompt.txt)和[四组配色](skills/phone-scene-photo/references/palettes.json)可单独阅读和修改。
- [离线工具](skills/phone-scene-photo/references/export.md)用 Python 3 标准库导出镜头页、评片页、版本对照和批次索引。只用对话时无需运行脚本。

仓库仅含文字与代码。你可以提供自己的参考照片、设备型号或界面素材。导出的 HTML 会内嵌你选择的照片，分享前请检查内容。

## 测试

在仓库根目录运行。

```bash
python3 -B -m unittest discover -s skills/phone-scene-photo/scripts/tests
```

代码与随附文档采用 [MIT 许可](LICENSE)。
