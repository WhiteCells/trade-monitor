# OKX 行情台 · Frontend

OKX 行情分析与交易平台的独立单页前端。构建产物 `frontend/dist` 由 FastAPI 以静态文件方式托管，所有数据通过同源 `/api/v1` 只读接口获取。

## 技术栈

- Vite 7 + React 19 + TypeScript（strict）
- react-router-dom v7
- @tanstack/react-query v5
- lightweight-charts v5
- 纯 CSS（CSS 变量设计系统，无 Tailwind / MUI / 外部字体 / CDN）
- Vitest + @testing-library/react + jsdom
- ESLint（typescript-eslint + react-hooks）

## 快速开始

环境要求：Node.js >= 20（已在 Node 24 验证），npm >= 10。

```bash
cd frontend

npm ci

cp .env.example .env.local
npm run dev
```

开发服务器默认运行在 <http://localhost:5173>，并将 `/api` 代理到
`http://127.0.0.1:8000`。先启动后端：

```bash
# 在仓库根目录
uv run trade serve
```

> 如果 shell 中设置了 `NODE_ENV=production`，npm 默认会省略 devDependencies。
> 此时请追加 `--include=dev`，否则 `vite`、`vitest`、`tsc` 不可用。

### 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `VITE_API_BASE_URL` | `/api/v1` | API 基础路径。生产环境同源部署保持默认即可；填绝对 URL 需后端配置 CORS。 |

样例见 `.env.example`。Vite 在构建时注入该变量，修改后需重启开发服务器或重新构建。

## 常用命令

```bash
npm run dev        # 开发服务器 + /api 代理
npm run build      # tsc --noEmit && vite build，输出 dist/
npm run preview    # 预览构建产物
npm run lint       # ESLint（0 error / 0 warning）
npm test -- --run  # 单次运行全部单元测试
npm run test:run   # 同上
```

当前测试基线：**10 个测试文件 / 44 个用例全部通过**，覆盖：

- `src/lib/format.ts` 的价格、百分比、万/亿、相对时间、时长、新鲜度
- `src/api/client.ts` 的 URL 拼接、detail 解析、非 2xx、网络错误、AbortSignal、超时
- `SignalBadge` 多空/中性/无信号
- `EmptyState` / `ErrorState` / `ErrorBoundary`
- `MarketTable` 空状态、字段渲染、过期标记、行内链接导航
- 信号筛选、数据健康延迟判定、周期排序

## 目录结构

```text
frontend/
├── public/favicon.svg
├── src/
│   ├── api/
│   │   ├── client.ts        # fetch 封装：超时、AbortSignal、detail 解析、ApiError
│   │   ├── types.ts         # 与 /api/v1 契约一一对应的类型
│   │   └── queries.ts       # 统一 queryKey、轮询、staleTime、React Query hooks
│   ├── components/          # 布局、导航、表格容器、徽章、骨架、空/错态、错误边界
│   ├── features/
│   │   ├── overview/        # 行情总览 + 市场表格
│   │   ├── markets/         # 行情列表、K 线详情、lightweight-charts、多周期指标
│   │   ├── signals/         # 日线趋势突破扫描 + 筛选逻辑
│   │   ├── data-health/     # 数据健康 + 延迟严重度算法
│   │   └── settings/        # 只读配置与系统状态
│   ├── hooks/               # usePageTitle、useNow
│   ├── lib/                 # format、constants、cx、errors
│   ├── pages/               # 404
│   ├── styles/              # tokens / base / layout / components / pages
│   ├── test/setup.ts
│   ├── App.tsx
│   └── main.tsx
├── .env.example
├── .gitignore
├── eslint.config.js
├── index.html
├── package.json
├── tsconfig.json
└── vite.config.ts
```

## 页面与路由

| 路由 | 页面 | 行为 |
| --- | --- | --- |
| `/` | 行情总览 | 4 个指标卡、采集器状态条、市场表格；15 秒轮询 |
| `/markets` | 行情列表 | 全部标的快照，支持标的搜索，作为顶栏第五个入口 |
| `/markets/:instId?bar=1H` | 行情详情 | K 线（1m/5m/15m/1H/4H/1D）、趋势信号卡、9 周期指标表；周期写入 URL query |
| `/signals` | 趋势信号 | 日线突破扫描、标的关键词 + 状态筛选、手动刷新 |
| `/data` | 数据健康 | 总体状态、错误列表、标的/周期明细、异常高亮、仅看异常 |
| `/settings` | 设置 | 只读配置、系统版本、采集器状态、配置文件位置 |
| `*` | 404 | 返回总览/行情入口 |

顶栏包含品牌、5 个导航入口、后端连接状态圆点（`/health`）。页脚标注只读研究与免责声明。

### 交互约定

- 所有页面均提供加载骨架、空状态、错误重试和无数据降级。
- 轮询统一设置 `refetchIntervalInBackground: false`，窗口失焦或后台标签页不轮询。
- 手动刷新按钮通过 `refetch()` 触发，并显示 `aria-busy`。
- 行情表格支持横向滚动，滚动容器 `tabIndex=0` 且带 `aria-label`，键盘可操作。
- 表格行可点击进入详情；标的名称同时是真实链接，保证键盘与读屏可用。
- 信号不只依赖颜色，徽章内含中文文字；焦点样式统一使用青色描边。
- 数字全部集中在 `src/lib/format.ts`；价格按量级决定小数位，成交量使用万/亿单位。

## API 契约

基础路径：`/api/v1`。前端只读，不发送写请求。

| 方法 | 路径 | 返回 |
| --- | --- | --- |
| GET | `/health` | `{ status, version, uptime_seconds, time }` |
| GET | `/system/status` | `{ version, data_root, config_path, server_time, collector }` |
| GET | `/config` | `{ okx, market, data, strategy }` |
| GET | `/market/overview` | `{ generated_at, instruments, summary, collector }` |
| GET | `/market/instruments` | `InstrumentSummary[]` |
| GET | `/market/instruments/{inst_id}/candles?bar=1H&limit=300` | `{ inst_id, bar, candles }` |
| GET | `/market/instruments/{inst_id}/features` | `{ inst_id, updated_at, bars }` |
| GET | `/signals/trend` | `{ generated_at, instruments }` |
| GET | `/features/latest?bar=1m` | `{ bar, generated_at, rows }` |
| GET | `/data/health` | `{ generated_at, root, ok, instruments, errors }` |

完整字段定义见 `src/api/types.ts`，与需求文档逐字段一致。

### 错误处理

- 非 2xx：读取响应体，优先解析 FastAPI 的 `detail`（字符串或 `[{ msg }]` 数组），
  抛出带 `status` / `detail` / `path` 的 `ApiError`。
- 超时：默认 15 秒，抛出 `ApiError`（status 408, kind timeout）。
- 外部 `AbortSignal`：抛出标准 `AbortError`，React Query 可安全取消。
- 网络失败：收敛为 status 0 的中文错误，UI 显示重试按钮。

## 部署

### 1. 构建

```bash
cd frontend
npm ci --include=dev   # 或 npm install
npm run build
```

产物：

```text
frontend/dist/index.html
frontend/dist/assets/index-*.js
frontend/dist/assets/index-*.css
frontend/dist/favicon.svg
```

### 2. 由 FastAPI 托管

后端将 `frontend/dist` 作为静态目录挂载，并为 SPA 提供 fallback 到 `index.html`：

```python
from fastapi.staticfiles import StaticFiles

app.mount("/", StaticFiles(directory="frontend/dist", html=True), name="frontend")
```

API 路由需在静态挂载之前注册，确保 `/api/v1/*` 不会被 SPA fallback 拦截。
前端使用 BrowserRouter，因此直接访问 `/markets/BTC-USDT-SWAP` 时服务器必须返回
`index.html`（`StaticFiles(html=True)` 已满足要求）。

### 3. 缓存建议

- `index.html`：`no-cache`
- `/assets/*`：内容哈希文件，可设置长缓存 `immutable`

## 设计说明与假设

- **时间戳**：K 线 `ts` 同时兼容秒与毫秒；图表统一归一化为秒，排序去重后再渲染。
- **资金费率**：契约字段为比例值（如 `0.0001`），UI 乘以 100 显示为百分比（`0.0100%`）。
- **多周期表**：固定展示 1m/5m/15m/1H/4H/1D/1W/1M/1Y 九行；后端缺失的周期显示 “—”，
  未知周期追加到末尾。
- **数据延迟**：按周期自身长度判断，超过 1.5 个周期标记“延迟”，超过 3 个周期标记“异常”；
  1W/1M/1Y 不会被按分钟阈值误报。
- **行情列表页**：为满足顶栏 5 个入口并给详情页提供可发现的列表入口，额外增加了
  `/markets` 列表页；它复用总览的市场表格与 `/market/overview` 数据。
- **密钥**：前端不包含任何密钥输入或存储逻辑，只展示后端返回的 `configured` 状态；
  `/config` 的敏感字段由后端脱敏。
- **后端未就绪时**：顶栏显示“离线”，各页面展示可重试的错误态，不会白屏。
- **仓库根目录未改动**：按任务约束只修改 `frontend/`；`node_modules`、`dist` 通过
  `frontend/.gitignore` 忽略。npm cache 使用任务指定的仓库根 `.npm-cache`。
