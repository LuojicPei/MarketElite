# MarketElite 公网生产与作品集演示站部署指南（v1.0.1）

> 适用定位：**作品集 + 公开只读体验站（Positioning A）** —— 访客可直接在线查看实时数据底座、DataOps 血缘、4-Track 评测成绩、免 Key 红蓝压测与沙盒复盘；同时通过只读守卫、BYOK 机制与自选股双写 Cookie/Storage 隔离多租户数据并严防 API 额度刷爆。  
> 开发者与新开会话交接约束参见 [AGENTS.md](../AGENTS.md)。

---

## 1. 服务器前置要求
- Ubuntu 22.04 / 24.04 海外 VPS（推荐 `2C4G`；**若使用 `2C2G` / `1.6Gi` 可用内存机器**，部署前务必先挂载 `4GB` Swap 并使用仓库内置的一键脚本 [deploy_prod.sh](../scripts/deploy_prod.sh) 走“停服释放物理内存 → 单核限额构建前端”，详见 [首次部署复盘手册](./DEPLOYMENT_POSTMORTEM_2026-11-27.md)）
- **参考容量基线**（定位 A + Cloudflare 代理）：`2C2G` 约支持 **`30~80` 人同时常规浏览** / **`5~15` 人同时重度查询**（冷门 GEX 或 AI SSE，受单 `uvicorn` 与 15 连接 DB 池约束）；升级至 `2C4G` 并开启 `--workers 2` 后可扩至 **`100~250` 人浏览** / **`10~30` 人重度并发**。
- 已安装 Docker & Docker Compose Plugin（阿里云等海外机房若默认内网 DNS 导致境外域名解析异常，建议为系统 `systemd-resolved` 与 `/etc/docker/daemon.json` 配置 `"dns": ["1.1.1.1", "8.8.8.8"]`）
- 已解析至服务器公网 IP 的域名（推荐 Cloudflare DNS：**首次签发证书前保持灰色云朵 DNS Only**，待网站 HTTPS 正常打开后再切 **`Full (strict)` + 橙色云朵代理**）

---

## 2. 克隆代码与安全配置 `.env`

> **密钥安全原则**：GitHub 仓库不含任何真实密钥；请仅在部署服务器本地创建并保护 `.env`。

```bash
git clone https://github.com/LuojicPei/MarketElite.git
cd MarketElite
cp .env.example .env
```

编辑服务器本地 `.env` 时，重点关注以下 **4 组关键参数**：

```env
# 1. 公网域名与数据库强密码
MARKETELITE_DOMAIN=marketelite.yourdomain.com
MARKETELITE_ACME_EMAIL=your_email@example.com
POSTGRES_USER=marketelite
POSTGRES_PASSWORD=请替换为高强度随机密码

# 2. 基础行情 Key（仅用于后台定期更新数据库，不直接暴露给访客）
ALPACA_API_KEY=你的_Alpaca_Key
ALPACA_SECRET_KEY=你的_Alpaca_Secret
FRED_API_KEY=你的_FRED_Key
FINNHUB_API_KEY=你的_Finnhub_Key
SEC_EDGAR_USER_AGENT=MarketElite your_email@example.com

# 3. 保护作者大模型钱包（强制访客自带 BYOK Key）
ALLOW_SERVER_LLM_FALLBACK=false

# 4. 定位 A：开启公网作品集只读守卫，防止陌生人触发 Eval / 管道 / 熔断修改
PUBLIC_SHOWCASE_READONLY=true
ADMIN_API_TOKEN=请替换为高强度管理员令牌
```

---

## 3. 启动全栈生产容器与数据初始化

> **低内存（2C2G）与构建隔离提示**：
> - [docker-compose.prod.yml](../docker-compose.prod.yml) 默认启动 **6 个核心服务**（约 `460MiB` 内存，2C2G 轻松常驻），`Redis` 限制 `--maxmemory 128mb`；`Arize Phoenix` 已移入 `observability` 按需 Profile（需 `>= 4GB` 内存时可设 `PROD_ENABLE_TELEMETRY=true` 并追加 `--profile observability`）。
> - `docker-compose.dev.yml` 与 `docker-compose.prod.yml` 共用 `marketelite-frontend:latest` 镜像标签且内置不同 `NEXT_PUBLIC_API_BASE_URL`（本地 `:8100` vs 生产同源 `""`）。同机测试生产配置前务必执行 `docker compose -f docker-compose.prod.yml build frontend` 重建镜像，切勿直接复用本地 dev 镜像。

```bash
# 推荐：全机型通用一键更新/部署（<2.6Gi 内存自动切 2C2G 安全模式：停服释放内存 + --cpus=1 --memory=1050m 编译前端；仅改后端则秒过且不重编前端）
bash scripts/deploy_prod.sh

# 首次部署前若尚未拉代码或需强制全量重编，可追加：
bash scripts/deploy_prod.sh --skip-pull --force-backend --force-frontend

# 标准 2C4G+ 手动启动方式（不停止在运行容器；已内置 NODE_OPTIONS=--max-old-space-size=450 与依赖缓存分层）
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml ps
```

*(如遇任何公网排障、DNS 偏转或小内存优化细节，参见 [首次部署故障复盘与工程防复发记录](./DEPLOYMENT_POSTMORTEM_2026-11-27.md)。)*

### 数据初始化（二选一）：
- **路径 A（已在 `.env` 填好免费行情 Key）**：触发一次全量实时数据同步
```bash
docker exec marketelite-prod-worker python -m scripts.sync_once
```
- **路径 B（尚未申请外部 Key，先用 0-Key 演示快照上线看效果）**：
```bash
docker exec marketelite-prod-api python -m scripts.seed_demo_snapshot
```

*(同时，系统首次无 Key 空库启动时 `startup_market_bars_warmup` 也会自动调用 `ensure_demo_snapshot_seeded` 完成初始化，且**不会覆盖任何已有真实数据**。)*

---

## 4. Cloudflare 与 Caddy 反代安全要点
- **SSL/TLS 模式**：Cloudflare 控制面板选择 **Full (strict)**，配合 [Caddyfile](../infra/caddy/Caddyfile) 自动签发 Let's Encrypt 证书。
- **SSE 实时推流零缓冲**：`Caddyfile` 已针对 `/api/*` 设置 `flush_interval -1`，确保 Investigator 流式调研（SSE）与 HITL 中断响应实时返回不卡顿。
- **Arize Phoenix 私网隔离**：[docker-compose.prod.yml](../docker-compose.prod.yml) 将 Phoenix UI (`6007`) 默认绑定至 `127.0.0.1`，管理员运维排查时可通过 SSH 隧道安全查看：
```bash
ssh -L 6007:127.0.0.1:6007 root@你的VPS_IP
```
- **解锁中台运维按钮**：当作者本人访问公开网站「数据与评测中台」需要在线重跑 4-Track Eval 或触发增量管道时，只需在页面管理员令牌输入框中传入 `.env` 里的 `ADMIN_API_TOKEN` 即可解锁。
