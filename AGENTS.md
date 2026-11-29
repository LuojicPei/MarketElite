# MarketElite Engineering Handoff & Workspace Guide (`AGENTS.md`)

> Purpose: Give any newly opened AI session or human developer an accurate, concise map of MarketElite's architecture, non-obvious engineering invariants, and verification commands. Written as plain engineering facts — always verify against current source files before claiming behavior.

---

## 1. Repository Map & Runtime Topology

- **Monorepo Layout**:
  - `backend/` — FastAPI gateway (`:8100`), deterministic quant/data pipelines, LangGraph multi-agent orchestration (`Investigator`, `Debate & Risk Critic`, `Watchdog`), FastMCP server, and `tests/` (**93** pytest cases).
  - `frontend/` — Next.js 14 App Router workstation (`:3100`), 3-theme Liquid Glass UI, TradingView Lightweight Charts, ECharts, and `react-grid-layout`.
  - `evals/` — 4-Track full-stack eval datasets (`54` cases total across `evals/datasets/`) & deterministic Track 1 runner (`evals/run_eval.py`, `32` golden cases).
  - `docs/` & `infra/` — PostgreSQL 16 (`pgvector`) init SQL, Caddy reverse proxy (`infra/caddy/Caddyfile`), deployment & architecture docs.
  - `scripts/` — Production deployment automation ([deploy_prod.sh](./scripts/deploy_prod.sh)), auto-adapting between `2C2G` bounded builds and `2C4G+` standard builds.
- **Dev vs Production Compose Topology**:
  - **Local Dev**: `docker compose -f docker-compose.dev.yml --profile web up -d` launches `marketelite-postgres` (`:5433`), `marketelite-redis` (`:6380`), `marketelite-phoenix` (`:6007`), and `marketelite-frontend` (`:3100`), paired with local Uvicorn (`cd backend && python run.py` on `:8100`).
  - **Public VPS Prod**: [docker-compose.prod.yml](./docker-compose.prod.yml) runs `postgres`, `redis` (`--maxmemory 128mb`), `api`, `worker`, `frontend`, and `caddy` (`:80/:443`), with `phoenix` gated behind `--profile observability`.

> **Critical Image Tag Guard (`marketelite-frontend:latest`)**: `docker-compose.dev.yml` (`NEXT_PUBLIC_API_BASE_URL=http://localhost:8100`) and `docker-compose.prod.yml` (`NEXT_PUBLIC_API_BASE_URL=""`) both build the `marketelite-frontend:latest` tag. Never reuse a dev-built image in production or vice versa — rebuild with the target compose file (`--build frontend`).

---

## 2. Critical Engineering Invariants (Do Not Regress)

1. **Zero Public 403 Sync & Visibility-Aware Auto-Refresh** ([MarketCockpit.tsx](./frontend/src/components/MarketCockpit.tsx), [useAutoRefresh.ts](./frontend/src/hooks/useAutoRefresh.ts))
   - Public visitors must never see a clickable button calling `POST /api/pipeline/sync` (returns `403` when `PUBLIC_SHOWCASE_READONLY=true`).
   - Top-left status capsule renders a passive, non-clickable 2-line indicator (`● 数据时间` + `HH:MM`) updated via `DATA_SYNCED_EVENT` (`notifyDataSynced`). All six views poll silently via `useAutoRefresh` only while `document.visibilityState === "visible"` and catch up on tab switch if stale `>= 30s`.

2. **Public Domain Watchlist Multi-Tenancy** ([clientSettings.ts](./frontend/src/lib/clientSettings.ts))
   - Auto-generated `ws-*` `workspaceId` values on non-localhost origins must be persisted immediately to both `localStorage` (`marketelite_workspace_id_v1`) and a `SameSite=Lax` cookie (`marketelite_ws`) so full page reloads never generate a fresh ID and orphan user watchlists.

3. **Options Radar & GEX Snapshot Safety** ([alpaca.py](./backend/app/services/providers/alpaca.py), [OptionsRadarModule.tsx](./frontend/src/components/OptionsRadarModule.tsx), [pipeline.py](./backend/app/services/pipeline.py))
   - `_fetch_options_chain_raw` fetches contracts, snapshots, and spot concurrently; snapshot pagination starts at `page_limit=350` and falls back to `150` if Alpaca returns `400 DeadlineExceeded` or times out.
   - Frontend symbol/bucket switches use `AbortController` and keep per-load switching smooth without global sticky lockouts across rapid symbol changes.
   - `_build_valid_gex_snapshot` refuses to persist `OptionsGexSnapshot` rows with `spot_price <= 0` or `contracts_analyzed <= 0` (prevents 0-option tickers like small caps from failing `DQ-03`).

4. **Crypto On-Chain & Half-Day MOC Resilience** ([onchain.py](./backend/app/services/providers/onchain.py), [resilience.py](./backend/app/services/resilience.py), [moc_proxy.py](./backend/app/services/providers/moc_proxy.py))
   - `fetch_onchain_liquidity_pulse` tolerates `418` blocks on Binance `premiumIndex` without discarding valid OI, funding history, or taker ratios, and uses `soft_ttl_resolver` (`90s` soft TTL when `status != "ok"`, `900s` when healthy).
   - `compute_moc_proxy_from_bars` filters out zero-volume closing-print artifact bars (e.g., `13:00 ET` on Thanksgiving half-days) and supports Black Friday `12:45–13:00 ET` windows.

5. **Discover News 21-Item Completeness & Anti-Degradation** ([news_discover.py](./backend/app/services/news_discover.py), [DiscoverNewsShelf.tsx](./frontend/src/components/DiscoverNewsShelf.tsx))
   - `marketwatch.com` blocks server-side HTML scraping with DataDome `401` and stays in `_PAYWALL_DIRECT_DOMAINS` (still indexed in `all_corpus` for multi-source corroboration, never shown as a 1-line `summary_only` primary card).
   - Candidate verification uses `asyncio.Semaphore(10)` across two waves (`0:34`, then `34:72` only if `< 24` verified) and never falls back to unverified stubs when `verify_full_text=True`.
   - `get_or_refresh_discover_news` coalesces concurrent live refreshes (`_INFLIGHT_LIST_TASKS`), auto-heals cached items containing blocked domains or truncated counts, and merges non-blocked historical items up to `limit` if a transient fetch returns fewer items.
   - `DiscoverNewsShelf` debounces `ResizeObserver` updates via `requestAnimationFrame`.

6. **Laptop Multi-DPI Proportional Scaling & Build Safety** ([globals.css](./frontend/src/app/globals.css), [OverviewBentoGrid.tsx](./frontend/src/components/OverviewBentoGrid.tsx), [layout.tsx](./frontend/src/app/layout.tsx))
   - `@media (min-width: 1280px) and (max-width: 1759px)` sets `html { font-size: 90% }` alongside `OverviewBentoGrid` (`isLaptopScale = width >= 1200 && width < 1700` -> `gridRowHeight = 23`, `gridMargin = [11, 11]`), keeping `1920px+` / `2560×1440` untouched at `100%`. Header nav stays single-row via `min-[1360px]:flex-nowrap`.
   - Fonts load locally from `@fontsource` packages — never re-introduce build-time `next/font/google` fetches.

7. **Low-RAM VPS (`2C2G`) & Build/Probe Guardrails** ([check_keys.py](./backend/scripts/check_keys.py), [deploy_prod.sh](./scripts/deploy_prod.sh), [backend/Dockerfile](./backend/Dockerfile), [frontend/Dockerfile](./frontend/Dockerfile))
   - CFTC COT probe must use Socrata v2 `/resource/6dca-aqww.json?$limit=1` (never `/api/v3/` which streams entire historical history and OOMs `2C2G` hosts) via `_bounded_probe_get` (`12s` timeout + `4 MiB` byte cap).
   - Both [backend/.dockerignore](./backend/.dockerignore) and [frontend/.dockerignore](./frontend/.dockerignore) exclude `.venv/`, `tests/`, `node_modules/`, and `.next/`; [backend/Dockerfile](./backend/Dockerfile) installs `pyproject.toml` dependencies before `COPY app scripts` (`PYTHONPATH=/app`) and strips the empty dist-info stub so Python edits rebuild in `< 1s` (`api` image shared with `worker`).
   - [frontend/Dockerfile](./frontend/Dockerfile) locks installs via [frontend/package-lock.json](./frontend/package-lock.json), sets `NODE_OPTIONS=--max-old-space-size=450` + `NEXT_TELEMETRY_DISABLED=1` inside `builder` (isolated from `runner`), and defaults `NEXT_BUILD_CMD="npx next build --no-lint"` (still runs `tsc` typecheck).
   - Always update `1.6Gi` / `2C2G` VPS hosts with `bash scripts/deploy_prod.sh` (stops containers + drops page cache when `MemTotal < 2600MiB`, compiles `frontend/` inside `--cpus=1 --memory=1050m --memory-swap=1200m`, brings stack up `--no-build`, and verifies `/health` + DQ). Never run an unbounded `docker compose build` while all 6 containers are running on `2C2G`.

---

## 3. Standard Verification Checklist

Run these after modifying code in the corresponding area:

```powershell
# Backend lint (specify files being changed) & full unit/regression tests (93 tests)
cd backend
.\.venv\Scripts\python.exe -m ruff check app/services/news_discover.py app/services/pipeline.py app/services/resilience.py app/services/providers/alpaca.py scripts/check_keys.py tests/test_check_keys.py tests/test_market_api.py tests/test_dataplatform.py tests/test_microstructure_modules.py
.\.venv\Scripts\python.exe -m pytest -q

# Track 1 offline golden evals (32 cases)
cd ..
.\backend\.venv\Scripts\python.exe .\evals\run_eval.py

# Frontend production build + rebuild local dev container (:3100 -> :8100)
docker compose -f docker-compose.dev.yml --profile web up -d --build frontend
```

With the backend running on `:8100`, verify DataOps health (`DQ-01 ~ DQ-06` should report `health_score: 100.0`, `6/6 pass`):
```powershell
.\backend\.venv\Scripts\python.exe -c "import httpx; print(httpx.get('http://127.0.0.1:8100/api/dataplatform/overview', timeout=15).json()['quality'])"
```

---

## 4. Document Index

- [README.md](./README.md) — Project overview, 5 workstations, 0-key vs live key quickstart.
- [CHANGELOG.md](./CHANGELOG.md) — Release history (`1.0.0` & `1.0.1` production/UX/data hardening).
- [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) — Full-stack topology, 3 closed-loop agents, 9 security & stability boundaries.
- [docs/MARKET_DATA_SPEC.md](./docs/MARKET_DATA_SPEC.md) — 5-layer market structure, GEX assumptions, microstructure fallbacks, and DQ rules.
- [docs/UI_DESIGN_SYSTEM.md](./docs/UI_DESIGN_SYSTEM.md) — 3-theme Liquid Glass, Zero-Border Aurora Deck, multi-DPI laptop scaling, compositor hygiene.
- [docs/DEPLOY_VPS.md](./docs/DEPLOY_VPS.md) — `dailystocklab.com` style Positioning A VPS deployment, 2C2G tuning, Cloudflare/Caddy guide.
- [docs/DEPLOYMENT_POSTMORTEM_2026-11-27.md](./docs/DEPLOYMENT_POSTMORTEM_2026-11-27.md) — First `2C2G` production rollout incident analysis & permanent fixes.
- [docs/ROADMAP.md](./docs/ROADMAP.md) — Phase 0 through `v1.0.1` delivery milestones.
- [evals/README.md](./evals/README.md) — 4-Track (54-case) dataset specs and evaluation execution.
