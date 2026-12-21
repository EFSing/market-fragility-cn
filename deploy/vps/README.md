# Google VPS 每小时构建与 GitHub Pages 发布

Google VPS 每小时采集数据并生成中文静态看板。发布门禁核对标题、24 个模块、内嵌视图模型、裸露的异常占位文本和有效数据源数。通过后，发布器把页面和公开 AI 总结写入临时 Git 仓库，创建根提交，再覆盖远端 Pages 分支。线上分支只有一个可达提交，旧的不可达对象由托管平台回收。可选的 Google Drive 归档在页面发布后增量同步每日研究产物和白名单状态。

## 1. 准备环境

使用具备 systemd 的 Ubuntu 或 Debian，准备 Python 3.12 或更新版本、对应的 venv 模块、Git、OpenSSH 客户端和 util-linux。系统 Python 较旧时，可通过 `PYTHON_BIN` 指定本机已安装的解释器。让服务账号 `market-fragility` 拥有应用目录和数据目录的写权限。以下以安装目录 `/opt/market-fragility-cn` 为例，可替换成实际安装路径并同步修改服务文件。

~~~bash
cd /opt/market-fragility-cn
sudo -u market-fragility -H bash deploy/vps/install.sh
sudo -u market-fragility -H env DRY_RUN=1 MFCN_BUILD_FIXTURE=1 bash deploy/vps/run-hourly.sh
~~~

脚本创建项目内虚拟环境、安装运行依赖并初始化目录。离线演练验证门禁和单提交构造，预览保存在 `dist/index.dry-run.html`。如需在上线前连真实数据源演练，以服务账号运行 `DRY_RUN=1 bash deploy/vps/run-hourly.sh`。这会读取实网数据，构建过程使用临时的数据副本。

## 2. 设置发布权限

1. 用服务账号生成专用 SSH 密钥，例如 `ssh-keygen -t ed25519 -f ~/.ssh/market-fragility-pages`。将公钥加入目标 GitHub 仓库的 **Settings → Deploy keys → Add deploy key**，选中 **Allow write access**。私钥保留在 VPS 服务账号的 SSH 目录中。发布器可使用服务账号的标准 SSH 配置或 `GIT_SSH_COMMAND` 选用这把钥匙。
2. 按 GitHub 公布的 SSH 主机指纹核实目标机并设好 `known_hosts`。无人值守连接需要能够在服务账号下完成认证。页面分支需要允许这把部署密钥进行覆盖推送，主分支可继续使用原有保护规则。
3. 在 `/etc/market-fragility-cn.env` 填实际配置。该文件只由管理员维护，填私钥的文件路径。使用已配置的仓库远端 `origin` 时可省略 `MFCN_REMOTE_URL`。下列 `OWNER` 和 `REPOSITORY` 都是占位符。

~~~ini
DATA_DIR=/opt/market-fragility-cn/data
MFCN_REMOTE_URL=git@github.com:OWNER/REPOSITORY.git
GIT_SSH_COMMAND="ssh -i /home/market-fragility/.ssh/market-fragility-pages -o IdentitiesOnly=yes -o BatchMode=yes"
TZ=Asia/Shanghai
MFCN_MIN_LIVE_OR_CACHED=10
MFCN_INCLUDE_HEALTH=0
MFCN_RETRY_ENABLED=1
FRED_API_KEY=
~~~

`FRED_API_KEY` 可选，建议配置免费申请的 FRED API Key。配置后 FRED 采集自动切换至官方 JSON API 并按本地缓存做增量拉取（日/周频回看 35 天、月/季频回看 180 天以覆盖官方修订），避免云主机访问 `fredgraph.csv` 触发 403；留空时兼容沿用 `fredgraph.csv`。

4. 将服务文件安装到 systemd 后，可由部署负责人手动启动一次服务创建页面分支。分支首次出现后，在目标仓库的 **Settings → Pages** 中选择 **Deploy from a branch**，设置为 `gh-pages` 与 `/(root)`。可选 `MFCN_INCLUDE_HEALTH=1` 会在页面旁发布只含汇总计数和发布时间的 `health-summary.json`。 [GitHub Deploy Keys](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys) · [GitHub Pages 发布分支](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)

## 3. 安装并启动定时器

AI 总结也从 `/etc/market-fragility-cn.env` 读取可选配置。

- `DEEPSEEK_API_KEY` 提供总结服务密钥，留空时沿用本地报告或展示占位。
- `DEEPSEEK_MODEL` 默认使用 `deepseek-reasoner`。
- `MFCN_AI_SUMMARY_ENABLED` 默认 `1`，设为 `0` 时仅读取已有报告。

调度采用**低谷时段硬门禁 + 实质变化触发 + 防抖护栏**机制（按北京时间运行，不再限制固定早/午/晚窄窗口）：

- **低谷硬门禁**：工作日 `00:00–09:00`、`12:00–14:00`、`18:00–24:00` 及周末全天为低谷；工作日 `09:00–12:00` 与 `14:00–18:00` 一律跳过（返回 `peak_hours`），仅 `--force-ai-summary` 可手动突破。
- **四类实质变化触发**（剔除 `as_of`、日历倒计时及微幅噪音，满足任一即可）：
  1. **核心状态切换**：`fsi`、`fragility_chain`（含阶段）、`corporate_private_credit`、`ai_capex_sensitivity`、`lpi_regime`、`funding_pressure`、`yield_curve_2y10y` 任一变化（双向）。其中前四项主线**升级进入 `elevated` / `stress` / `confirmed`**（严格高于基准）走 `alert_upgrade` 快车道，其余记为 `status_change`。
  2. **关键指标显著跳动 / 显著异常清单变化**：`|ΔFSI| >= 0.25`、`|ΔLPI| >= 0.15`、`|ΔVIX| >= 1.5`、`|ΔHY OAS| >= 10 bp`、`|ΔSOFR-IORB| >= 5 bp`、`|Δ10Y-2Y| >= 8 bp`、`|ΔDIX| >= 2.0 个百分点`（`metric_shift`），或 `notable_indicators` 集合新增/消退（`notable_change`）。
  3. **数据底座大幅修复**：降级源（`cached + stale + unavailable`）总数较基准减少 `>= 5` 个（`data_recovery`）。
  4. **新交易日收盘**：`market_close_date` 严格推进（`new_market_close`），保证每个美股交易日收盘后至少刷新一次；周末及休市日不推进则零调用。
- **防抖冷却与单日上限**：`alert_upgrade` 冷却 `30 分钟`，其余触发冷却 `3 小时`；按北京时间自然日硬上限 `4 次/天`（`daily_limit_reached`）。
- **状态与旧缓存兼容**：公开 `ai-summary.json` 随页面发布；调度基准 `trigger_baseline` 与生成历史 `generation_history_bj`（保留最近 48 小时或 10 条）仅存于 VPS 本地 `$DATA_DIR/ai-summary.json`。缺失 `trigger_baseline` 的旧缓存在低谷且快照变化/收盘推进并满足冷却上限时以 `baseline_init` 平滑初始化；冷启动在低谷时段以 `initial_report` 生成。

~~~bash
sudo install -m 0644 deploy/vps/market-fragility-cn.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start market-fragility-cn.service
sudo systemctl enable --now market-fragility-cn.timer
systemctl list-timers market-fragility-cn.timer
journalctl -u market-fragility-cn.service -n 100 --no-pager
~~~

默认采用低并发采集，服务内存上限为 512 MiB，最长启动时间为 15 分钟。每小时触发一次，附加最多 120 秒错峰，关机期间错过的触发可在恢复后补跑。文件锁保护同一个数据目录，同时触发的构建会跳过。 [systemd 内存限制](https://www.freedesktop.org/software/systemd/man/latest/systemd.resource-control.html) · [systemd 定时器](https://www.freedesktop.org/software/systemd/man/255/systemd.timer.html)

## 4. Google Drive 研究归档

在 VPS 安装 `rclone`，并在 `/etc/market-fragility-cn.env` 配置以下选项。`MFCN_GDRIVE_ARCHIVE_ENABLED` 默认 `0`，只接受 `0` 或 `1`。下例按已有 `emotion-index` 定时服务的配置路径与 `scheduled.lock` 设置，实际路径以该服务的环境文件和 `ExecStart` 为准。

~~~ini
MFCN_GDRIVE_ARCHIVE_ENABLED=1
MFCN_RCLONE_REMOTE=gdrive
MFCN_GDRIVE_ROOT=MarketFragility
RCLONE_CONFIG=/var/lib/emotion-index/rclone/rclone.conf
MFCN_RCLONE_LOCK_FILE=/opt/emotion-index/.runtime/tmp/scheduled.lock
MFCN_ARCHIVE_LOCAL_RETENTION_DAYS=7
~~~

两个项目使用同一个 `rclone.conf` 和同一个独占锁文件，防止同时刷新 OAuth Token。也可约定在配置文件同级目录使用 `rclone.lock`，并让 `emotion-index` 的同步命令持有同一把锁。省略 `MFCN_RCLONE_LOCK_FILE` 时，归档器默认使用 `RCLONE_CONFIG` 同级的 `rclone.lock`。未设 `RCLONE_CONFIG` 时，锁默认位于 `$DATA_DIR/.refresh/rclone.lock`。手工执行 `emotion-index` 的同步命令时也应持有约定的锁。

两个进程的运行账号都需要打开锁文件的权限，以及对配置文件和其父目录的读写权限。rclone 刷新 Token 时会在同一目录原子替换配置文件。使用同一个受限服务账号可以保留配置目录的私有权限。采用不同账号时，请在启用前确认替换后的配置文件仍可由两个账号读写。锁文件应始终保留在原路径。

当天首次发布、出现新 AI 研报、或首次在北京时间 22:00 后发布时，归档器把公开研报、浓缩快照、gzip HTML 和白名单状态暂存到 `$DATA_DIR/archive-stage/`，增量复制到 `gdrive:MarketFragility/`。每天的 HTML 和指标快照使用最后一次成功同步的版本，同日不同版本的研报逐份保留。`health.json` 的异常诊断只保留在 VPS 本地，归档内保留结构化健康记录。`MFCN_ARCHIVE_LOCAL_RETENTION_DAYS` 控制成功同步后的本地暂存保留天数，云端历史继续保留。

归档在门禁、发布和本地页面更新成功后运行。共享锁占用、同步失败或耗尽本次归档预算时记录告警，已发布页面继续可用。`DRY_RUN=1` 使用门禁通过的 `dist/index.dry-run.html` 和独立暂存，调用 `rclone copy --dry-run`。直接使用 `scripts.archive_gdrive` 时可加 `--force --dry-run` 验证打包与连接，且保留正式归档的节流状态。

## 重试和排障

- **关键源退化**在此前在线、本次报告为不可用或缓存时触发。`MFCN_KEY_SOURCES` 可按逗号分隔配置源标识，`MFCN_RETRY_MAX_ATTEMPTS` 可设为 0–3。三次重试的最小等待分别为 5、15、30 分钟。进程预算默认 780 秒，每次等待后需再留出 180 秒构建与发布时间。放不下的等待保存在数据目录的 `.refresh` 中，下次定时触发且达到最早执行时刻后继续，其间保留线上正常页面。退出码 `75` 表示已延后重试。自然滞后的过期数据不计入触发。
- **门禁失败**可运行 `.venv/bin/python -m scripts.refresh_guard validate-html --html dist/index.html` 查看原因。默认至少需要 10 个具有有效观测日和抓取时间的在线或缓存源。页面不完整或有效源不足时，命令返回非零并保留之前发布的分支。运行时最近健康状态在 `$DATA_DIR/health.json`。
- **发布失败**先看服务日志，再核对执行账号的 SSH 密钥、主机校验、远端仓库与页面分支权限。干跑只在本机确认页面与孤立提交符合要求。直接使用发布器时可加 `--require-live` 限制为实网产物。
- **资源不足**可检查 `journalctl` 是否出现 OOM 或超时。`MFCN_LOW_MEMORY=1` 在服务中默认启用。手动运行时可保留相同设置，以复现服务的采集并发度。
