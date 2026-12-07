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

实网冒烟仅读取上游，状态与缓存写入自动清理的临时目录。Windows 有 D 盘时使用 `D:\Temp`。所有单测使用模拟响应或本地数据。

## 数据与状态

- `src/mfc/sources/` 中的采集器共享 `HttpClient` 与 `HealthRegistry`。每项结果携带来源、真实观测日期、带时区的抓取时间，以及在线、缓存、过期或不可用状态。下游应检查状态后再使用数据。
- `data/fred-cache/` 保存逐日去重的 FRED 原始观测和 H.4.1 周度观测。设置 `MFCN_FORCE_FRED_CACHE=1` 可使 FRED 跳过请求并读取已有缓存。当前格式为每个观测保存抓取时间。两列旧 CSV 只能保留文件最后修改时间作为本地缓存记录时间。
- 纽约联储 BGCR 的 `last/1000` 遇到请求上限时改用日期范围接口。财政部拍卖默认使用 Fiscal Data 新版接口，并支持旧版与 TreasuryDirect。FOMC 决议日历区分利率决议与政策战略会议。
- VIX 期限结构优先使用 Cboe 官方日线，同一观测日才参与配对。备选使用 FRED 的 VIXCLS 和 VXVCLS。资金费率按已结算的 8 小时周期验证，并以百分比输出。
- `StateStore` 原子写入独立 JSON 文件，包含健康记录、链式状态、SPY 集中度、看板状态和 GEX 历史。SPY 样本门槛按 60 个不同持仓日期计算。
