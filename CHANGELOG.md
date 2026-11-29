# Changelog

All notable releases and engineering milestones of **MarketElite** are documented in this file.

## [1.0.1] - 2026-11-29

Production deployment hardening, live UX/freshness upgrades, and reliability fixes following the initial `dailystocklab.com` (`2C / 1.6Gi RAM`) rollout.

### Fixed & Hardened

#### Deployment & Infrastructure
- **CFTC Connectivity Probe OOM Fix ([backend/scripts/check_keys.py](./backend/scripts/check_keys.py))**: Switched Socrata `/api/v3/views/6dca-aqww/query.json` (which ignored v2 `$limit=1` and streamed full historical datasets) to `/resource/6dca-aqww.json`, added `_bounded_probe_get` (`12s` per-probe timeout + `4 MiB` response cap + flushed output), and added unit tests ([backend/tests/test_check_keys.py](./backend/tests/test_check_keys.py)).
- **Offline Build-Safe Typography ([frontend/src/app/layout.tsx](./frontend/src/app/layout.tsx))**: Replaced build-time `next/font/google` fetches with self-hosted `@fontsource-variable/inter`, `@fontsource/instrument-serif`, and `@fontsource-variable/jetbrains-mono`.
- **Low-RAM Production Compose Tuning ([docker-compose.prod.yml](./docker-compose.prod.yml))**: Gated `phoenix` behind `--profile observability` (with `PHOENIX_ENABLE_AUTH: "false"` parity), defaulted `ENABLE_TELEMETRY=${PROD_ENABLE_TELEMETRY:-false}`, capped Redis with `--maxmemory 128mb`, and added `start_period: 30s` on the `api` healthcheck.
- **2C2G Safe Build & One-Command Deploy Recipe ([scripts/deploy_prod.sh](./scripts/deploy_prod.sh), [backend/Dockerfile](./backend/Dockerfile), [frontend/Dockerfile](./frontend/Dockerfile))**: Added `backend/.dockerignore` & `frontend/.dockerignore`, reordered `backend/Dockerfile` to cache `pyproject.toml` dependencies before copying `app/` (`PYTHONPATH=/app`), committed [frontend/package-lock.json](./frontend/package-lock.json), bounded `frontend/Dockerfile` builder V8 heap (`NODE_BUILD_MAX_OLD_SPACE_SIZE=450`) + `NEXT_TELEMETRY_DISABLED=1` + `--no-lint` default (`tsc` remains active), pinned explicit `image:` tags in [docker-compose.prod.yml](./docker-compose.prod.yml), and added diff-aware `scripts/deploy_prod.sh` (`< 2600MiB` hosts automatically stop services and run frontend compilation inside `--cpus=1 --memory=1050m --memory-swap=1200m`).

#### Live Data Resilience & Data Quality
- **Options Radar Concurrency & Alpaca Retry ([backend/app/services/providers/alpaca.py](./backend/app/services/providers/alpaca.py), [OptionsRadarModule.tsx](./frontend/src/components/OptionsRadarModule.tsx))**: Parallelized contracts, snapshots, and spot fetches inside `_fetch_options_chain_raw`, added `limit=350 -> 150` fallback on Alpaca `400 DeadlineExceeded` / timeouts, wired `AbortController` and non-blocking switching overlays in the UI, and fixed stuck loading states.
- **Empty GEX Persistence Guard (`DQ-03`) ([backend/app/services/pipeline.py](./backend/app/services/pipeline.py))**: Extracted `_build_valid_gex_snapshot` across `sync_options_gex` and `ensure_asset_persisted` so 0-contract tickers or `spot_price <= 0` responses are never written to `options_gex_snapshots`, keeping Data Quality `DQ-03` green (`6/6` pass in [test_dataplatform.py](./backend/tests/test_dataplatform.py)).
- **Crypto On-Chain Binance `418` Tolerance ([backend/app/services/providers/onchain.py](./backend/app/services/providers/onchain.py), [resilience.py](./backend/app/services/resilience.py))**: Preserved `openInterestHist`, `fundingRate`, and `takerlongshortRatio` whenever Binance `premiumIndex` returns `418`, aligned 30-day OI axes in [OnChainPulseModule.tsx](./frontend/src/components/OnChainPulseModule.tsx), and added `soft_ttl_resolver` (`90s` retry TTL on degraded payloads).
- **Half-Day MOC Session Fix ([backend/app/services/providers/moc_proxy.py](./backend/app/services/providers/moc_proxy.py))**: Excluded zero-volume closing-print artifact bars (e.g., `13:00 ET` on Thanksgiving Black Friday) so valid `12:45–13:00 ET` tail shares compute cleanly ([test_microstructure_modules.py](./backend/tests/test_microstructure_modules.py)).
- **Discover News 21-Item Stability & Anti-401 Guard ([backend/app/services/news_discover.py](./backend/app/services/news_discover.py))**: Added `marketwatch.com` to `_PAYWALL_DIRECT_DOMAINS` (due to DataDome `401`), added Yahoo RSS true-outlet attribution (`_infer_rss_source_from_url`) + CNBC Tech RSS, replaced unthrottled 56-way parallel scraping with `asyncio.Semaphore(10)` two-wave verification, removed unverified-stub fallback when `verify_full_text=True`, added `_INFLIGHT_LIST_TASKS` request coalescing + anti-degradation cache merging, and added unit coverage in [test_market_api.py](./backend/tests/test_market_api.py).

#### Frontend UX, Persistence & Scaling
- **Public Domain Watchlist Persistence ([frontend/src/lib/clientSettings.ts](./frontend/src/lib/clientSettings.ts))**: Persisted auto-generated `ws-*` `workspaceId` values to both `localStorage` (`marketelite_workspace_id_v1`) and `SameSite=Lax` cookie (`marketelite_ws`) across public-domain reloads.
- **Passive Sync Capsule & Silent Auto-Refresh ([frontend/src/hooks/useAutoRefresh.ts](./frontend/src/hooks/useAutoRefresh.ts), [MarketCockpit.tsx](./frontend/src/components/MarketCockpit.tsx))**: Replaced the public-`403` sync trigger with a compact passive 2-line status pill (`● 数据时间 HH:MM`), wired `DATA_SYNCED_EVENT` and visibility-aware polling across all six views (`市场总览`, `我的关注`, `个股详情`, `投研与风控台`, `模拟盘与复盘`, `数据与评测中台`), and added 30s catch-up on tab focus.
- **Laptop Multi-DPI Scaling & Render Isolation ([globals.css](./frontend/src/app/globals.css), [OverviewBentoGrid.tsx](./frontend/src/components/OverviewBentoGrid.tsx), [DiscoverNewsShelf.tsx](./frontend/src/components/DiscoverNewsShelf.tsx))**: Added native `html { font-size: 90% }` scaling at `1280px–1759px` (`rowHeight=23, margin=[11,11]`) while keeping `1920px+` / `2560×1440` monitors at `100%`, enforced single-row `min-[1360px]:flex-nowrap` header layout, isolated `QuickTickerSearchForm`, removed nested Bento `motion.div` wrappers, and debounced `DiscoverNewsShelf` `ResizeObserver` via `requestAnimationFrame`.
- **Docs & Postmortem**: Added [AGENTS.md](./AGENTS.md), [docs/DEPLOYMENT_POSTMORTEM_2026-11-27.md](./docs/DEPLOYMENT_POSTMORTEM_2026-11-27.md), and refreshed architecture, data spec, design system, roadmap, and VPS deployment guides.

## [1.0.0] - 2026-11-27

First production-complete open-source release (**1 Deterministic Market Cockpit + 3 Closed-Loop Agents + DataOps & 4-Track Eval Governance Platform**).

### Added & Shipped
- **Five Flagship Workstations**:
  1. **市场总览 (Market Overview Cockpit)**: Macro Regime & Net Liquidity (`WALCL - WTREGEN - RRPONTSYD`), VIX term structure (`9D/Spot/3M`), HY/IG credit spreads, Market Breadth, 11-sector rotation heatmap, Estimated GEX (`Call Wall / Put Wall / Zero Gamma`), 6+6+12 Microstructure modules (FINRA ATS dark pool, Institutional Flow, CFTC COT, On-Chain Crypto Pulse, Top Movers), and bilingual live news discovery.
  2. **我的关注 (My Watchlist & Asset Inspector)**: Drag-and-drop multi-tenant watchlist (`X-Workspace-Id`), per-stock candlestick + intraday structure charts, live consensus EPS & catalysts, and instant AI copilot launcher.
  3. **投研与风控台 (Multi-Agent Copilot & Risk Critic)**:
     - **Investigator**: LangGraph multi-step agent with 8 read-only FastMCP tools (`Streamable HTTP`), lazy SEC 10-K/10-Q/8-K Hybrid RAG (`pgvector + tsvector` RRF), 40 categorized rotating Chinese prompt chips (`10s` cadence), and collapsible multi-turn thread archive.
     - **Bull vs Bear CRO Debate Arena**: Manual-launch adversarial debate (Zero auto-LLM waste on tab switch), plain-Chinese `key_insights`, and 7-tile Key Levels matrix.
     - **Risk Critic & HITL Gate**: Deterministic 1% max-loss position sizing, ATR / Options Wall bracket ladder preview, and PostgreSQL-persisted `AsyncPostgresSaver` `interrupt()` pause/resume approval flow.
  4. **模拟盘与复盘 (Multi-Broker Portfolio, Watchdog & Evolution Lab)**:
     - Unified adapter supporting **6 account modes**: 24/7 Local Sandbox (`$100k`), Alpaca Paper, Interactive Brokers Flex (Read-Only), Binance Spot (Read-Only), Trading212 (`Live/Demo` Read-Only), and Universal CSV Import (Robinhood/Futu/Schwab).
     - Non-blocking SWR progressive loader + 45s Redis broker state cache.
     - 24/7 Watchdog Autopilot Sentinel, Net Equity vs SPY curve, 2x2 Discipline × Outcome scatter matrix, AI Portfolio Post-Mortem Coach, and pinnable Playbook Iron Rules.
  5. **数据与评测中台 (DataOps & 4-Track Eval Governance Platform)**:
     - Real-time 16-table 4-layer warehouse lineage graph (`ODS → DWD → DWS → ADS`), Redis hot-cache telemetry & circuit breakers, 6 automated Data Quality (DQ) health checks, RAG & Episodic Memory corpus governance, FinOps cost tracking, and **4-Track Full-Stack Evals (54 cases)**: `Golden Benchmark (32)`, `Agent Sandbox (6)`, `RAG Faithfulness (8)`, `Red-Team Safety (8)`.
- **Open-Source Cold-Start & Security Architecture**:
  - Zero-Key Static Demo Snapshot (`backend/scripts/seed_demo_snapshot.py` + automatic empty-DB startup fallback) — zero secrets shipped, ready to run out of the box without any external keys.
  - Positioning A public showcase hardening (`PUBLIC_SHOWCASE_READONLY`, `ADMIN_API_TOKEN`, `ALLOW_SERVER_LLM_FALLBACK=false`) + browser-local BYOK credential transport.
- **3-Theme Liquid Glass UI Engine**: Light Glass, Warm Sand Paper, and Obsidian Dark themes with Zero-Border Aurora interactive cards.
