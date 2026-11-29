# MarketElite 工程演进与交付里程碑档案（Phase 0 → v1.0.1）

> 记录 **MarketElite** 从底层基础设施骨架到全栈 DataOps、4-Track Eval 治理平台及生产级可用性加固的完整落地阶段。当前后端回归单测（**93 项**）与 4-Track 评测（**54 项**）全部通过。

| 演进阶段 | 核心目标 | 已交付关键能力与代码落点 | 状态 |
| :--- | :--- | :--- | :--- |
| **Phase 0** | 工程底座与可观测起步 | Monorepo 架构、`docker-compose`（`PostgreSQL 16 + pgvector` / `Redis 7` / `Arize Phoenix`）、FastAPI `/health` 探针与 Next.js App Router 底座 | ✅ 已交付 |
| **Phase 1** | 确定性数据中台与弹性缓存 | Alpaca/FRED/Finnhub/FMP/Binance/CFTC 数据管道、指数退避重试 + Redis 熔断器 + Soft/Hard 双 TTL 缓存、Net Liquidity / Estimated GEX / RVOL / 广度纯 Python 算子 | ✅ 已交付 |
| **Phase 2** | 高密度驾驶舱与图表可视化 | `/api/dashboard/overview`、TradingView Lightweight Charts K 线（EMA/Volume/GEX 水位叠加）、ECharts 板块热力与收益曲线、Bull vs Bear 对抗面板与 Price Ladder | ✅ 已交付 |
| **Phase 3** | 真 Agent 主脑 + FastMCP + SEC 混合 RAG | `FastMCP (Streamable HTTP)` 8 项只读工具、SEC EDGAR 懒加载 `pgvector + tsvector` RRF 混合检索、LangGraph `Investigator`（4 道防死循环/超窗防线）、SSE 流式推演与线程存档 | ✅ 已交付 |
| **Phase 4** | 独立风控对抗、HITL 断点与多券商账户 | `AsyncPostgresSaver` 持久化、`Risk Critic` 1% 硬限仓与 Bracket 标尺、6 类统一券商适配（Sandbox / Alpaca / IBKR Flex / Binance RO / Trading212 / CSV）、多租户 `X-Workspace-Id` 隔离 | ✅ 已交付 |
| **Phase 5** | 24/7 Watchdog 哨兵、记忆与 Golden Eval | `WatchdogAutopilotManager` 后台主动巡检、平仓后 2×2 四象限归因与 Alpha vs SPY、AI 周期教练、`EpisodicMemory` 置顶铁律库、`evals/run_eval.py`（32 条确定性基准） | ✅ 已交付 |
| **v0.8 – v0.9** | 微结构 6+6+12 与 Liquid Glass 三主题引擎 | 补全 FINRA ATS 暗池、机构资金流、链上脉搏、领涨领跌榜与双语即时新闻翻译；重构晨雾白 / 暖砂纸 / 曜石黑 Liquid Glass 主题与 Zero-Border Aurora 无边框极光卡片 | ✅ 已交付 |
| **v1.0.0** | DataOps 与 4-Track Eval 中台 + 零密钥开源就绪 | **数据与评测中台**（16 表 4 层数仓血缘、6 项 DQ 审计、RAG 治理、FinOps、4-Track 54 条评测集与基线对比）；`PUBLIC_SHOWCASE_READONLY` 只读守卫；红蓝对抗大白话重构、40 条分类提示词与问答折叠、券商 45s Redis 缓存 + 前端 SWR 秒切；**0-Key 静态演示快照 Seed** | ✅ 已交付 |
| **v1.0.1** *(当前最新)* | 公网首 deploy 加固、全站静默保鲜与可用性精修 | 修复 CFTC 探针 OOM 与自托管 `@fontsource` 构建；`useAutoRefresh` 全站静默刷新 + 被动 `数据时间 HH:MM` 状态胶囊；公网自选股 `localStorage + Cookie` 双写；期权 `limit=350→150` 并发切换与 `DQ-03` 空快照写入拦截；链上 Binance `418` 容错与黑五半日 MOC 修复；Discover 21 条限流校验与防降级合并；笔记本 `1280px–1759px` 90% 等比缩放；固化前后端 `.dockerignore`、后端依赖层缓存、[frontend/package-lock.json](../frontend/package-lock.json) 及 [deploy_prod.sh](../scripts/deploy_prod.sh) `2C2G` 一键防 OOM 部署流水线 | ✅ 已交付 |
