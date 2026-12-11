# Market Fragility CN

中文版市场脆弱性看板的公开数据采集层。Phase 1 提供 57 条宏观序列的目录，以及融资、联储资产负债表、财政部、波动率、期货持仓、ETF 持仓、行情与期权和加密永续资金费率采集器。公开接口均无需 API 密钥。

## 本地运行

在项目根目录使用 Python 3.12 和项目内的虚拟环境。

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:PYTHONDONTWRITEBYTECODE = '1'
.venv\Scripts\python.exe -m pytest -v
.venv\Scripts\python.exe scripts/smoke_sources.py --offline
.venv\Scripts\python.exe scripts/smoke_sources.py --live
```

实网冒烟仅读取上游，状态与缓存写入自动清理的临时目录。单测和构建优先使用 `D:\Temp`。如果该路径实际指向归档区，改用系统临时目录。所有单测使用模拟响应或本地数据。

## 数据与状态

- `src/mfc/sources/` 中的采集器共享 `HttpClient` 与 `HealthRegistry`。每项结果携带来源、真实观测日期、带时区的抓取时间，以及在线、缓存、过期或不可用状态。下游应检查状态后再使用数据。
- `data/fred-cache/` 保存逐日去重的 FRED 原始观测和 H.4.1 周度观测。设置 `MFCN_FORCE_FRED_CACHE=1` 可使 FRED 跳过请求并读取已有缓存。当前格式为每个观测保存抓取时间。两列旧 CSV 只能保留文件最后修改时间作为本地缓存记录时间。
- 纽约联储 BGCR 的 `last/1000` 遇到请求上限时改用日期范围接口。财政部拍卖默认使用 Fiscal Data 新版接口，并支持旧版与 TreasuryDirect。FOMC 决议日历区分利率决议与政策战略会议。
- VIX 期限结构优先使用 Cboe 官方日线，同一观测日才参与配对。备选使用 FRED 的 VIXCLS 和 VXVCLS。资金费率按已结算的 8 小时周期验证，并以百分比输出。
- `StateStore` 原子写入独立 JSON 文件，包含健康记录、链式状态、SPY 集中度、看板状态和 GEX 历史。SPY 样本门槛按 60 个不同持仓日期计算。

## Phase 2 计算入口

`mfc.metrics.evaluate_dashboard(MetricsInputs(...), as_of=日期)` 接收采集层已解析的数据并返回各模块结果。每项状态带有中英文名称、观测日和触发原因。读取历史快照与保存本次有效状态由调用方分别使用 `load_gex_history`、`load_dash_snapshots`、`update_gex_history`、`update_chain_state`、`update_dash_state` 完成。

- LPI 和美债基差代理至少需要两个同周有效因子或期限，扩展分位起步需要 52 个样本。尾部收益以 LPI 周三之后首个周收盘为起点，只统计走完整个观察期的路径。久期供给使用公告发行额，缺失时采用已知的中标额。
- 准备金和 GDP 统一为十亿美元计算。Phase 1 未保存发布版本，季度 GDP 历史统一滞后 45 天进入计算。四周余额变化使用目标观测日前后两天内最近的实测值。
- 跨板块相关性使用完整对齐的 11 只 ETF 和 10／21 个交易日收益。NDX 代理在杠杆基金净仓分位不高于 10 时触发，也可由四周内自该区间回升且净仓增加触发。
- 企业信用与 AI 基建压力分别计票。比值走低代表分子跑输分母。20 日相对收益为负且位于过去 756 个交易日最弱的两成时触发，至少需要 250 个有效观测。银行项要求 KBE 和 KRE 相对 SPY 同时满足上述条件且均自 20 日高点回撤至少 3%。芯片项额外要求 60 日相对收益为负。
- AI 基建、大厂和数据中心篮子使用各腿同日复权收盘收益等权累乘。缺任一成分时保留原持仓，待全体收盘价齐备后再估值和调仓。广度项要求全篮子可评估、20 日跌幅至少 10% 的股票占比达到 25%，同时站上 50 日和 200 日均线的比例各低于 50%。
- 每条线按当天 0、1、2、至少 3 项触发分四档，少于 3 项可评估时显示资料不足。卡片保留最近可用观测日，早于美股收盘基准的读数标为待补验。信用模块另列 FRED 投资级、高收益和 CCC 有效收益率供核对绝对融资成本。
- GEX 默认使用 4% 无风险利率、零股息率及 100 股合约乘数，利率和股息率可由调用方传入。看涨 GEX 为正、看跌为负。净 GEX 只是按持仓规模计算的放大器代理。

## Phase 3A 构建与前端接口

```powershell
.venv\Scripts\python.exe scripts/build.py --fixture --no-save-state --output dist/dashboard.json
.venv\Scripts\python.exe scripts/build.py --no-save-state --output dist/index.html
```

- `--fixture` 使用合成多周期数据进行全离线构建。若同时设置 `MFCN_FORCE_FRED_CACHE=1`，只有 FRED 数据换成 `--data-dir` 中的现有 FRED 缓存，缺失的条目显示不可用。实网构建中的此环境变量也只控制 FRED。
- `--no-save-state` 使用临时缓存与状态副本。常规实网构建在 `--data-dir` 中保存健康、传导链、看板和 GEX 状态。演练模式始终隔离生产状态。`MFCN_OUTPUT` 可指定默认输出位置。
- `build_view_model` 和 JSON 文件提供相同的版本化接口。`modules` 包含 20 个有序模块，每张卡有 `explanation.what` 和 `explanation.current`。`chart_ids` 指向 `charts` 的数据配置，`chart_interactions` 包含三腿时间范围。`health.rows` 提供中文名称、状态、观测日与异常说明。
- `render_dashboard_html(view_model)` 在 `<script id="mfc-view-model" type="application/json">` 中嵌入同一份模型。

## Phase 3B 浅色研报看板

内嵌视图模型由浅色中文研报界面渲染，指标白话说明常驻于每张卡片。Node.js 环境可执行下面的浏览器回归。

~~~powershell
npm.cmd install --no-package-lock
npx.cmd playwright install chromium
npm.cmd run test:browser
~~~

## Phase 4 小型 VPS 定时发布

在 Google VPS 上由 systemd 每小时构建，检查页面和健康数据，再把静态产物以单个根提交覆盖到 GitHub Pages 的 `gh-pages` 分支。数据缓存和运行状态保留在 VPS 本地。部署者先在 VPS 应用目录执行 `bash deploy/vps/install.sh`，随后使用 `DRY_RUN=1 MFCN_BUILD_FIXTURE=1 bash deploy/vps/run-hourly.sh` 做离线演练。服务账号、Deploy Key、重试策略与 Pages 的完整配置见 [VPS 部署手册](deploy/vps/README.md)。
