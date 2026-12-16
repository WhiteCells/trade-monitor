# 架构说明

## 分层

后端采用四层结构，依赖方向单向：

~~~text
interfaces/    HTTP、CLI、进程入口
     |
application/   用例编排、缓存、查询服务、采集
     |
domain/        纯规则与数据结构（无文件、网络、框架依赖）
     ^
infrastructure/ 适配器：OKX、JSONL、配置、日志
~~~

infrastructure 可以被 application 调用，但 domain 不允许反向依赖任何层。这样策略回测、实时分析和 API 展示共用同一套规则，避免研究口径与线上口径漂移。

### domain

- indicators.py：MA、MACD、KDJ、RSI、ATR、ADX、VWAP、Volume Profile。
- strategy.py：策略常量、K 线清洗、仓位、指纹、验证状态。
- market_structure.py / zone_validation.py：趋势阶段、撑压区域与入场质量。
- exits.py / decision.py：止损、跟踪、时间退出与执行结论。
- trend_follow.py / trend_scalp.py / trend_rider.py：趋势策略。
- sources.py：策略指纹使用的源码路径映射，模块迁移时保持指纹稳定。

### application

- market_analysis.py：短线分析用例。
- analysis/：v3 与 trend-rider 分析、日线观察。
- backtesting/：事件回测与趋势回测。
- reporting/：多周期趋势报告。
- services/：市场查询、采集器管理、账户查询、数据健康、特征采集。
- research/：前向观察日志与规则冻结。

应用层不直接拼 HTTP 响应；API 路由把服务返回值交给 Pydantic 模型校验。

### infrastructure

- config.py：类型化配置、TOML 路径发现、校验、脱敏（不读环境变量）。
- okx_client.py：OKX v5 REST、签名与重试语义。
- http.py：共享 HTTP opener。
- storage.py：JSONL 追加写、原子替换、旧格式兼容。
- history.py：历史行情分页、续传、完整性清单。
- logging.py：控制台 + 轮转文件 + 可选 JSON 日志。

### interfaces

- api/：FastAPI 应用工厂、路由、Pydantic 契约、请求 ID、安全头、CORS、SPA 托管。
- cli/：argparse 注册表，命令按关注点拆分；展示格式化独立于命令实现。

## 请求流

~~~text
React Query
  -> GET /api/v1/market/overview
  -> FastAPI router
  -> MarketService（内存缓存，读 JSONL）
  -> Pydantic response_model
  -> JSON
~~~

行情查询不访问交易所：采集线程负责写入，读路径只读本地文件，因此交易所抖动不会拖慢看板。账户查询是唯一会访问私有 API 的读路径，10 秒缓存，需要管理令牌认证，未配置凭据时返回 503。

## 前端分层

~~~text
src/api        typed fetch + query keys + React Query hooks
src/features   按领域组织的页面与领域组件
src/components 无业务状态的通用组件
src/lib        格式化、校验、错误映射
src/styles     tokens / base / layout / components / pages
~~~

页面不直接调用 fetch；所有请求经过 api/client.ts，统一超时、取消、错误解析与 base URL。轮询在窗口失焦时暂停，避免后台标签页持续打接口。

## 配置与启动

create_app 接收 AppConfig，构造 MarketService、AccountService、CollectorManager，并挂到 app.state。lifespan 负责启动/停止采集线程。CLI serve 与 uvicorn factory 使用同一个工厂，测试可注入临时数据目录与静态目录。

## 扩展约定

- 新指标：domain 纯函数 + 单测，不引入 I/O。
- 新分析：application 用例，返回可序列化字典；API 增加 schema 和路由。
- 新数据源：实现 infrastructure 适配器，application 只依赖协议。
- 新页面：features 下建目录，api/queries.ts 增加 queryKey 与 hook。
