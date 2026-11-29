# MarketElite UI/UX 视觉与动效设计规范（v1.0.1 · Three-Theme Liquid Glass & Aurora）

> 美学准则：**去仪表盘塑料感与刺眼霓虹边框，以三套自研 Liquid Glass 材质结合 Zero-Border Aurora 无边框极光角标，构建克制、顺滑、适应多 DPI 屏幕的机构级投研终端。**

---

## 1. 三主题自适应引擎（Three-Theme Liquid Glass Engine）

支持顶部导航右上角一键即时切换，贯穿整个工作台、图表刻度、Markdown 研报与弹窗：

1. **晨雾白玻璃（Light Glass · Day Daylight）**
   - 柔和画廊纸感与半透明磨砂层叠加，`backdrop-filter: blur(8px) saturate(195%)` 等玻璃折射阶梯，在明亮办公环境下保持极佳纸感与零眩光。
2. **暖砂纸（Warm Sand Paper · Editorial Focus）**
   - 偏暖低蓝光米棕纸张色阶（`#efebe0` 背景），专为长时间读长篇 SEC 10-K 原文与研报设计，降疲护眼同时保留精确金融数字锐度。
3. **曜石黑（Obsidian Dark · Command Console）**
   - 深炭黑基底（`#050507`）配合微透黑曜石玻璃卡片与 1px 顶部漫反射高光边界，适合夜间盯盘与数据治理中台。

---

## 2. 核心设计语言与工程性能规范

### 2.1 自托管离线字体与数字对齐
- **零外网构建依赖（[layout.tsx](../frontend/src/app/layout.tsx)）**：全面使用 `@fontsource-variable/inter`、`@fontsource/instrument-serif`、`@fontsource-variable/jetbrains-mono` 自托管字体包，严禁回退依赖 `next/font/google`。
- **数字防抖**：全部价格、净值、Alpha 收益率、时间戳强制使用等宽字体（`font-mono` + `tabular-nums`）与 `whitespace-nowrap`。
- **美股标准涨跌色**：严格克制使用绿涨 `#10B981`、红跌 `#F43F5E` 与风控警示琥珀 `#F59E0B`，不喧宾夺主。

### 2.2 笔记本高 DPI 比例与单行顶栏规范
- **高分辨率笔记本等比缩放（[globals.css](../frontend/src/app/globals.css)、[OverviewBentoGrid.tsx](../frontend/src/components/OverviewBentoGrid.tsx)）**：
  - 在 `1280px–1759px` 视口区间（对应 `2880×1800 @ 200%` 等高分笔记本 `1440px` CSS 逻辑宽度）通过 `html { font-size: 90% }` 与 Bento `gridRowHeight = 23`、`gridMargin = [11, 11]` 实现原生 90% 密度协调排布；`>= 1760px`（`1920px` / `2560×1440` 显示器）保持 `100%` 不变。
- **单行液态玻璃顶栏与紧凑状态胶囊（[MarketCockpit.tsx](../frontend/src/components/MarketCockpit.tsx)）**：
  - 桌面宽屏通过 `min-[1360px]:flex-nowrap` 锁住单行不换行；超宽额外倒计时详情限定在 `min-[1820px]` 展示。
  - 左上角仅展示紧凑两行被动状态胶囊（绿/灰脉冲点 + `数据时间` / `HH:MM`），不暴露会触发 `403` 的公网手动同步按钮。

### 2.3 Zero-Border Aurora Deck、防重绘隔离与合成器动效
- **无边框极光角标卡**：用于「投研与风控台」、「模拟盘与复盘」及「数据与评测中台」子导航，剔除粗实线边框，以 `cubic-bezier(0.16, 1, 0.3, 1)` 与极角极光渐变表达激活态。
- **驾驶舱流畅度约束**：
  - 顶部代码搜索框独立封装为 `React.memo(QuickTickerSearchForm)`，输入按键不再触发底层全量 K 线和指标卡重绘；
  - 市场总览 Bento 卡片禁用大面积嵌套 `motion.div` 包装与复杂 `box-shadow` 过渡，悬停采用 `translate3d` GPU 合成器位移，`sticky` 顶栏启用 `transform-gpu`；
  - Discover 轮播卡片的 `ResizeObserver` 尺寸监听统一通过 `requestAnimationFrame` 防抖落盘，防止快速缩放触发同步回流抖动。
- **长文防拉长**：深度研报区限定固定可滚动视窗高度（`overflow-y-auto overscroll-contain`），多轮历史默认折叠为可展开手风琴。
