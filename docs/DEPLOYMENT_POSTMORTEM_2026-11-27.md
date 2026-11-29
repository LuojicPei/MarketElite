# MarketElite 首次公网生产部署故障复盘与工程防复发记录（2026-11-27）

> **生产环境**：阿里云 ECS（海外节点，2 vCPU / 1.6Gi 可用内存 / 40GB SSD / Ubuntu 24.04.2 LTS / 200 Mbps 峰值带宽）  
> **域名与边缘层**：`dailystocklab.com`（Cloudflare DNS + `Full (strict)` TLS + Caddy 2.8 自动 HTTPS）  
> **结果**：全栈已成功上线 `https://dailystocklab.com`；本文完整记录从部署受阻、逐层排障、定位真凶到代码级永久修复的全过程，供后续运维与开源社区部署避坑。

---

## 1. 事件总览：踩坑与破局清单

在从零将 **MarketElite v1.0.0** 推上 2C2G（可用内存 `1.6Gi`）公网服务器的过程中，先后遇到了 **6 个真实生产问题**，最终全部定位到具体底层原因并完成代码及配置固化：

| 序号 | 问题现象 | 真实根因 | 临时救急 / 线上处理 | 代码与配置永久修复 |
| :--- | :--- | :--- | :--- | :--- |
| **1** | Windows `ssh` 连接 22 端口 `Connection timed out` | 本机代理 TUN / Fake-IP 接管系统路由（本机 DNS 返回 `198.18.x.x`）阻断出站 TCP 22 | 通过 Cloudflare DoH 确认公网 `A` 记录生效，切阿里云 **Workbench 网页终端**直连 | 文档补充 DoH 公网核验与 Workbench 备选入口 |
| **2** | 物理内存仅 `1.6Gi` 且 `Swap: 0B` | 默认云镜像未开启 Swap；并行构建 `pgvector` C 编译 + `next build` 极易触发 OOM | 挂设 `4.0Gi` `/swapfile` 并按“后端串行 → 前端单独”顺序构建 | 更新 [DEPLOY_VPS.md](./DEPLOY_VPS.md) 增加 2C2G Swap 与串行构建指南 |
| **3** | `frontend` 构建报 `ETIMEDOUT 203.208.40.1:443` | `next/font/google` 构建期联网拉字体，阿里云默认内网 DNS 将 Google 解析至失效大陆 IP `203.208.40.1` | 宿主机 `systemd-resolved` 与 Docker 配置 `1.1.1.1 / 8.8.8.8` 后一次编译过（`117.4s`） | **移除 `next/font/google`**，改用自托管 `@fontsource` 字体包实现构建零外网依赖 |
| **4** | 全机两次飙升 `95.73% CPU` 彻底卡死，甚至新建终端失败 | `scripts/check_keys.py` 误调 Socrata CFTC v3 接口且传 v2 `$limit=1`，触发数百 MB 全量历史数据无上限流式灌入内存导致 Swap 爆死 | 重启隔离现场后，单接口 6 秒限流测速抓出 `CFTC v3` `Killed`，分步入库全部行情 | **修复 [check_keys.py](../backend/scripts/check_keys.py)** 改用 v2 `/resource/`，增加 `12s` 单探针超时 + `4 MiB` 体积熔断 + 回归单测 |
| **5** | 常驻 `phoenix` 吃掉 `~400MiB` 内存并报 `401` / `NameResolutionError` | 生产 Compose 启动全部 7 容器使空闲内存仅剩 `283Mi`；且遗漏 `PHOENIX_ENABLE_AUTH: "false"` | 停掉 `phoenix` 与 `ENABLE_TELEMETRY=false` 后 6 个核心容器仅占约 `460MiB` RSS | [docker-compose.prod.yml](../docker-compose.prod.yml) 将 `phoenix` 移入 `observability` Profile，生产默认关闭遥测且 `/health` 干净返回 `ok` |
| **6** | 证书刚下发即遭公网 `Next-Action` 自动化扫描 | 新域名进入 Let's Encrypt CT 日志后触发公开扫描器探测 | 确认前端为 Next `14.2.18` / React `18.3.1`（无 `middleware` 与 `"use server"`），开启 Cloudflare **`Full (strict)` + 橙色云朵代理** | 在 [DEPLOY_VPS.md](./DEPLOY_VPS.md) 明确“先灰云签证书 → 后橙云 `Full (strict)` 挡扫描”标准流程 |

---

## 2. 完整排障复盘（问题出现 → 排查验证 → 解决）

### 2.1 网络接入与环境体检（障碍 1 & 2）

1. **现象**：本地 PowerShell 执行 `ssh root@<VPS_IP>` 返回 `port 22: Connection timed out`，本地 `Resolve-DnsName` 解析域名返回代理虚拟地址 `198.18.0.38`。
2. **定位**：
   - 通过 Cloudflare 公网 DoH（`cloudflare-dns.com/dns-query`）绕过本机虚拟网卡实测，`dailystocklab.com` 权威 NS（`anton.ns.cloudflare.com` / `sreeni.ns.cloudflare.com`）已返回真实 `A` 记录（`TTL: 300`，确认为 **DNS Only** 灰云状态），排除 DNS 故障。
   - 改用阿里云控制台 **Workbench 网页终端** 登录 `admin` 账户，成功进入系统。
3. **体检发现**：
   - 操作系统：`Ubuntu 24.04.2 LTS (x86_64)`，`git 2.43.0` 已就绪，系统 `ufw` 为 `inactive`，`80/443` 端口空闲。
   - **关键隐患**：实际可用内存仅 `1.6Gi`（2G 虚拟机扣除内核保留内存），且 `Swap: 0B`。
4. **处理**：
   - 立即挂载 `4.0Gi` 持久 `/swapfile` 并写入 `/etc/fstab`；
   - 按「`postgres` → `phoenix` → `api` → `worker` 串行 build，再单独 `build frontend`」执行镜像构建，避免并行编译争抢内存。

---

### 2.2 前端 Docker 编译超时定位与根治（障碍 3）

1. **现象**：后端与数据库 4 个镜像顺利编译通过，但 `frontend` 执行 `RUN npm run build` 时在 `next/font` 步骤连报 `ETIMEDOUT` 失败：
   ```text
   FetchError: request to https://fonts.googleapis.com/css2?family=Inter:wght@100..900&display=swap failed
   errno: 'ETIMEDOUT' ... address: '203.208.40.1', port: 443
   error: connect ENETUNREACH 2401:3800:4002:801::1001:443
   ```
2. **排查定位**：
   - 在宿主机与 `node:24-alpine` 容器内同时对比测试外网连通性：
     - `https://paper-api.alpaca.markets` → `HTTP 401`（直连正常）
     - `https://api.stlouisfed.org` → `HTTP 301`（直连正常）
     - `https://finnhub.io` → `HTTP 302`（直连正常）
   - 说明服务器海外出口本身完全通畅，但系统默认的 `/run/systemd/resolve/stub-resolv.conf`（指向阿里云内网 DNS）把 Google 域名解析到了中国大陆无效地址 `203.208.40.1`。
   - 用公共 DNS 对比实测：`sudo docker run --rm --dns 1.1.1.1 --dns 8.8.8.8 node:24-alpine` 立即将 `fonts.googleapis.com` 解析为海外 IP `172.217.213.95`，并返回 **`Fonts OK: 200`** 与 **`Gemini OK: 404`**。
3. **双层修复**：
   - **运维层面**：向 `/etc/systemd/resolved.conf.d/99-dns.conf` 与 `/etc/docker/daemon.json` 写入 `["1.1.1.1", "8.8.8.8"]` 并重启守护进程。不仅让 `frontend` 在 `117.4s` 顺利打包成功，也同步打通了后端运行时对 `generativelanguage.googleapis.com`（Gemini BYOK）及新闻中文翻译接口的直连能力。
   - **代码防复发层面**：即使修好了服务器 DNS，开源项目在编译阶段强制联网请求 Google Fonts 仍对受限构建环境极不友好。本次已将 [layout.tsx](../frontend/src/app/layout.tsx)、[globals.css](../frontend/src/app/globals.css)、[tailwind.config.ts](../frontend/tailwind.config.ts) 与 [package.json](../frontend/package.json) 迁移至自托管字体包 **`@fontsource-variable/inter`、`@fontsource/instrument-serif`、`@fontsource-variable/jetbrains-mono`**，彻底实现 `next build` 零 Google Fonts 外网依赖。

---

### 2.3 全机两次 `95.73% CPU` 卡死的真凶追踪（障碍 4）

1. **现象**：
   - 全站首次拉起时一切正常（Caddy 自动通过 `tls-alpn-01` 签发 Let's Encrypt 证书，`/health` 与 Alpaca 42 只股票/新闻翻译全部 `200 OK`）。
   - 然而只要运行 `python -m scripts.check_keys`，机器便会迅速陷入假死：阿里云监控显示 **CPU `95.73% / 2 核`**，终端卡住 20 分钟无输出，甚至连 Workbench 新建标签页也无法打开，连带 `timeout 60` 也无法及时恢复。
2. **隔离排查**：
   - 强制重启回到控制台后，第一时间执行 `stop phoenix worker api` 冻结后台计算（释放出 `1.1Gi` 可用内存，彻底防止二次锁死）。
   - 查 `dmesg -T` 确认无硬件错误，再回看重启前的容器日志，发现：
     - `worker` 在 `14:05:09` 完成 `job_sync_macro_and_cboe` 仅耗时 `8.56s`；
     - 在 `14:15:00` 触发 `cron:job_sync_equities_and_options()` 时因为宿主机资源被锁死拖到了 `706.01s ! max retries 1 exceeded`；
     - 单独带 `asyncio.wait_for(..., timeout=30.0)` 隔离运行 `scripts.check_keys`，堆栈精准停在 **第 138 行 `response.aread()`**（即 `# 6. CFTC COT Socrata` 请求 `https://publicreporting.cftc.gov/api/v3/views/6dca-aqww/query.json`）。
3. **最终实锤**：在停掉后台任务的干净环境中，对所有外部数据源逐一做 `6 秒` 严格超时单步测速：
   ```text
   [200] Alpaca          0.63s (957B)
   [200] FRED            0.38s (368B)
   [200] Finnhub         0.25s (237297B)
   [200] Binance         0.15s (45B)
   [200] CFTC resource   0.98s (4720B)   <-- 正式业务代码实际调用的端点！
   CFTC v3               Killed           <-- check_keys.py 误用的旧端点！
   ```
   - **真凶水落石出**：[check_keys.py](../backend/scripts/check_keys.py) 第 139 行写了 Socrata 的 `/api/v3/views/6dca-aqww/query.json` 却传递了 v2 参数 `params={"$limit": 1}`。该 v3 端点会忽略 `$limit=1`，向 `httpx.get()` 全量流式传输数百 MB 历史全库 JSON。在这台 `1.6Gi` 物理内存的小主机上，数百 MB 缓冲瞬间吃光物理内存并把系统打入狂暴 Swap 抖动，直接导致整台主机锁死。
   - 而业务代码 [macro_feeds.py](../backend/app/services/providers/macro_feeds.py) 使用的是 v2 端点 `/resource/6dca-aqww.json?$limit=1`，实测仅 `4,720 字节`、耗时 `0.98s`。
4. **解决与验收**：
   - 在线上绕开旧版 `check_keys`，直接分段带超时校验 `SEC EDGAR` 并依次运行 `sync_macro_and_cboe`、`sync_btc_and_cftc`、`sync_equities_and_breadth`、`sync_options_gex`、`sync_calendars`、`build_and_persist_overview` 入库；
   - 将 [check_keys.py](../backend/scripts/check_keys.py) 修正为与主程序一致的 `CFTC_COT_PROBE_URL = "https://publicreporting.cftc.gov/resource/6dca-aqww.json"`，并将单请求封装为 `_bounded_probe_get`（强制 **`12s` 单探针超时 + `4 MiB` 响应体积熔断上限 + `flush=True` 实时输出**），同时编写回归单测 [test_check_keys.py](../backend/tests/test_check_keys.py)。

---

### 2.4 低内存容器瘦身与边缘 WAF 收尾（障碍 5 & 6）

1. **低内存瘦身**：
   - 全启 7 容器时内存已占用 `1.3Gi / 1.6Gi`，停掉私网调试用的 `phoenix` 后 6 个核心容器（`postgres`、`redis`、`api`、`worker`、`frontend`、`caddy`）内存瞬间降至 ~`460MiB` RSS，空余 `670Mi`~`1.1Gi` 缓冲。
   - 同时排查出生产 `phoenix` 曾报 `401 Unauthorized` 是因为 [docker-compose.prod.yml](../docker-compose.prod.yml) 相比 [docker-compose.dev.yml](../docker-compose.dev.yml) 漏配了 `PHOENIX_ENABLE_AUTH: "false"`；停用 Phoenix 时若 `.env` 的 `ENABLE_TELEMETRY=true`，则会导致 `api` 反复重连 `phoenix:6006`。
   - 现已将 `phoenix` 放入可选 `profiles: ["observability"]` 并补齐 `PHOENIX_ENABLE_AUTH: "false"`，生产 Compose 默认 `ENABLE_TELEMETRY=${PROD_ENABLE_TELEMETRY:-false}`，Redis `--maxmemory` 调优至 `128mb`，兼顾 2C2G 开箱即用与 4G+ 服务器按需开启全链路追踪。
2. **边缘防护**：
   - Caddy 日志在证书刚签发时记录到公网扫描器发出的 `POST /`（携带 `Next-Action: y` / `multipart/form-data`）。经检查前端使用 `Next 14.2.18` + `React 18.3.1`，无 `middleware` 也无 `"use server"` 动作端点。
   - 将 Cloudflare **SSL/TLS 加密模式** 从默认调整为 **`Full (strict)`**，并开启 **橙色云朵代理（Proxied）**，把扫描机器人与突发刷请求隔离在 Cloudflare 边缘节点之外。

---

## 3. 本次代码与配置防复发改动总览

- [backend/scripts/check_keys.py](../backend/scripts/check_keys.py)：修复 CFTC 探针 URL 为 `/resource/6dca-aqww.json`；新增 `_bounded_probe_get`（`12s` 超时 + `4 MiB` 字节熔断）与实时流式报告输出。
- [backend/tests/test_check_keys.py](../backend/tests/test_check_keys.py)：新增单测锁定 CFTC v2 端点（禁止回退 `/api/v3/`）与超大响应体熔断边界。
- [frontend/package.json](../frontend/package.json)、[frontend/src/app/layout.tsx](../frontend/src/app/layout.tsx)、[frontend/src/app/globals.css](../frontend/src/app/globals.css)、[frontend/tailwind.config.ts](../frontend/tailwind.config.ts)：全面改用自托管 `@fontsource` 字体，取消构建期 `fonts.googleapis.com` 联网下载。
- [docker-compose.prod.yml](../docker-compose.prod.yml) & [.env.example](../.env.example)：`phoenix` 设为按需 `observability` Profile（补齐 `PHOENIX_ENABLE_AUTH: "false"`），默认 `ENABLE_TELEMETRY=${PROD_ENABLE_TELEMETRY:-false}`，`redis` 上限调优为 `128mb`，`api` 增加 `start_period: 30s` 健康检查宽限期。
- [docs/DEPLOY_VPS.md](./DEPLOY_VPS.md)：补充 2C2G Swap、Docker DNS `1.1.1.1`、串行构建与“先灰云签证书 → 后橙云 `Full (strict)`”操作规范。

---

## 4. 二次发版复盘补记（2026-11-29 `v1.0.1`：固化 `2C2G` 安全构建配方）

1. **新发现隐患**：在 `v1.0.1` 热更新 `dailystocklab.com` 时，尽管 `4.0Gi` Swap 已启用，但在仍有 `postgres`/`redis`/`caddy` 运行（可用物理内存 `997 Mi`）时直接跑默认 `docker compose build frontend`，导致无内存上限的 `npm run build`（并发 `eslint` + `tsc` + webpack worker）打满物理内存并陷入硬盘 Swap 锁死；同时旧版 [backend/Dockerfile](../backend/Dockerfile) 缺乏 `.dockerignore` 且把 `COPY app` 放在 `pip install .` 之前，每次改动一行代码都会重走全量 `pip` 解析。
2. **容器级内存基准实测（`node:24-alpine` 单核限额）**：
   - `npm install` 匿名 RSS 峰值：`382.2 MiB`；
   - `NODE_OPTIONS="--max-old-space-size=384"` + `850 MiB` 零 Swap 限额：`next build --no-lint` 在编译中途 OOM 失败；
   - `NODE_OPTIONS="--max-old-space-size=450"` + `950 MiB` 零 Swap 限额：`npx next build --no-lint`（保留完整 TypeScript 类型检查）稳定通过，匿名 RSS 峰值 **`866.4 MiB`**；`--cpus=1 --memory=1050m --memory-swap=1050m` 端到端产出轻量运行镜像并实测 HTTP `200`。
3. **代码级永久固化**：
   - **后端缓存与上下文瘦身**：新增 [backend/.dockerignore](../backend/.dockerignore)，调整 [backend/Dockerfile](../backend/Dockerfile) 为先装 `pyproject.toml` 依赖再拷贝 `app/` 与 `scripts/`（`PYTHONPATH=/app`），并显式统一 [docker-compose.prod.yml](../docker-compose.prod.yml) 镜像 tag（`api` 与 `worker` 共用同一构建结果）。
   - **前端锁版本与防 OOM 护栏**：新增 [frontend/.dockerignore](../frontend/.dockerignore) 与 [frontend/package-lock.json](../frontend/package-lock.json)；在 [frontend/Dockerfile](../frontend/Dockerfile) `builder` 阶段注入 `NODE_BUILD_MAX_OLD_SPACE_SIZE=450`、`NEXT_TELEMETRY_DISABLED=1` 与 `NEXT_BUILD_CMD="npx next build --no-lint"`（与 `runner` 阶段隔离）。
   - **一键防 OOM 发布脚本**：新增 [scripts/deploy_prod.sh](../scripts/deploy_prod.sh)，自动识别宿主机总内存（`< 2600 MiB` 启用低内存模式）、按 `git diff` 跳过未改动端（仅改后端零停服）、在需要重编前端时先安全 `stop` 全栈释放缓存，再用 `--cpus=1 --memory=1050m --memory-swap=1200m` 受控构建并自动完成 `/health` 与 DQ 验收。

> 后续 11-28 至 11-29 完成的全站静默刷新、自选股持久化、期权/链上/MOC 容错、Discover 21 条新闻防降级与笔记本 90% 比例适配，详见 [CHANGELOG.md](../CHANGELOG.md) 与 [AGENTS.md](../AGENTS.md)。
