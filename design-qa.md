# Design QA

- source visual truth path: `/var/folders/5h/g3bgcb4s51l7v4rty0yvwgph0000gn/T/codex-clipboard-2d07ccb6-11f8-4336-aed7-0c457680c01b.png`
- implementation screenshot path: `/tmp/zhongji-manual-ui-final.png`
- viewport: 1280 × 720 CSS px
- pixels and density: source 2462 × 302 px; implementation 1280 × 720 px; browser density 1; toolbar按各自原始宽高比对照，未以像素密度差异作为问题
- state: TM-06 第一条说明书证据已定位到说明书 P14，并自动滚动到 `97,200 kg/post` 高亮区域

## Full-view comparison evidence

参考图只提供查看器顶部局部，因此以工具栏和画布顶部作为完整比较目标。当前实现保持白色工具栏、左对齐的上一页/页码/下一页、分隔线、缩放控制，以及浅灰文档背景和居中白色页面；文件切换保留为独立一行，避免多份图纸与页面控制挤在同一行。

## Focused region comparison evidence

同一次本地图片检查中对照了参考图与 `/tmp/zhongji-manual-ui.png`：控件顺序、页码胶囊、分隔线、缩放百分比和画布层级一致。字体沿用项目现有 Inter/Noto Sans SC；颜色沿用现有 surface/line/accent token；未引入替代图片或自绘图标。最终截图进一步确认页码保持单行，说明书内容清晰，证据框和定位按钮文案完整。

## Findings and comparison history

1. P2：初版页码在窄栏中出现换行。修复：页码胶囊增加最小宽度和 `whitespace-nowrap`。复验：最终截图显示 `14 / 17` 单行。
2. P1：初版跳页后高亮可能落在当前可视区之外。修复：添加高亮时同步滚动到证据矩形。复验：最终截图直接显示 P14 的 `97,200 kg/post` 高亮。
3. 字体、间距、颜色、图片质量、文案：无剩余 P0/P1/P2 差异。说明书由 PDF 矢量渲染，未栅格化替代；文案使用“说明书原文 / 定位 / P14”。

## Primary interactions tested

- 点击“说明书”后加载 17 页 PDF。
- 前后翻页、缩放工具栏可用。
- CHAS-01 说明书证据跳转到 P11。
- TM-06 两条说明书证据显示 P14/P15；第一条点击后自动滚动并高亮。
- 前端开发服务无编译错误或错误覆盖层；后端文件与规则接口均返回 200。

## Implementation checklist

- [x] DOCX 以缓存 PDF 展示
- [x] 工具栏按参考图分层排布
- [x] 说明书证据可定位、可高亮、自动滚动
- [x] 键盘焦点和按钮可访问名称保留

final result: passed
