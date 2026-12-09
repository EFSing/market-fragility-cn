#!/usr/bin/env bash
set -euo pipefail
umask 077

app_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd -- "$app_dir"
python="$app_dir/.venv/bin/python"
data_dir=${DATA_DIR:-"$app_dir/data"}
dist_dir="$app_dir/dist"
dry_run=${DRY_RUN:-0}
fixture=${MFCN_BUILD_FIXTURE:-0}
retry_enabled=${MFCN_RETRY_ENABLED:-1}
archive_enabled=${MFCN_GDRIVE_ARCHIVE_ENABLED-0}
min_live=${MFCN_MIN_LIVE_OR_CACHED:-10}
retry_limit=${MFCN_RETRY_MAX_ATTEMPTS:-3}
retry_budget=${MFCN_RETRY_RUN_BUDGET_SECONDS:-780}
key_sources=${MFCN_KEY_SOURCES:-"nyfed:SOFR,nyfed:BGCR,fed:iorb,fed:h41:WRESBAL,fed:h41:WTREGEN,treasury:dts,cboe:term_structure"}
export MFCN_LOW_MEMORY=${MFCN_LOW_MEMORY:-1}
export PYTHONDONTWRITEBYTECODE=1

log() {
    printf '[%s] %s\n' "$(date -Is)" "$*" >&2
}

if [[ ! -x "$python" ]]; then
    log '虚拟环境未就绪，请先运行 deploy/vps/install.sh。'
    exit 1
fi
if ! command -v flock >/dev/null; then
    log '未找到 flock，请安装 util-linux。'
    exit 1
fi
if [[ ! "$archive_enabled" =~ ^[01]$ ]]; then
    log 'MFCN_GDRIVE_ARCHIVE_ENABLED 只允许设为 0 或 1。'
    exit 1
fi
if [[ ! "$dry_run" =~ ^[01]$ || ! "$fixture" =~ ^[01]$ || ! "$retry_enabled" =~ ^[01]$ ||
      ! "$min_live" =~ ^[1-9][0-9]*$ || ! "$retry_limit" =~ ^[0-3]$ || ! "$retry_budget" =~ ^[1-9][0-9]*$ ]]; then
    log '环境配置无效，请检查布尔开关、有效源门槛、重试上限和耗时预算。'
    exit 1
fi
if [[ "$fixture" == 1 && "$dry_run" != 1 ]]; then
    log '演练数据只能在 DRY_RUN=1 时用于本地校验。'
    exit 1
fi

mkdir -p -- "$data_dir" "$dist_dir"
data_dir=$(cd -- "$data_dir" && pwd)
state_dir="$data_dir/.refresh"
mkdir -p -- "$state_dir"
exec 9>"$state_dir/hourly.lock"
flock -n -E 75 9 || {
    lock_status=$?
    if [[ "$lock_status" == 75 ]]; then
        log '已有构建持有运行锁，本次跳过。'
        exit 0
    fi
    log "获取构建锁失败（退出码 $lock_status）。"
    exit "$lock_status"
}

work=$(mktemp -d "$dist_dir/.hourly.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
before="$work/health-before.json"
after="$data_dir/health.json"
html="$work/index.html"
retry_file="$state_dir/retry-plan"
retry_baseline="$state_dir/retry-baseline.json"
attempt=0

if [[ "$dry_run" == 0 && "$retry_enabled" == 1 && -f "$retry_file" ]]; then
    if ! read -r attempt due < "$retry_file" || [[ ! "$attempt" =~ ^[1-3]$ || ! "$due" =~ ^[0-9]+$ ]] ||
       [[ ! -f "$retry_baseline" ]]; then
        log '延迟重试状态无效，请检查数据目录中的 .refresh 文件。'
        exit 1
    fi
    if (( $(date +%s) < due )); then
        log "尚未达到第 $attempt 次重试的最早时间，本次跳过。"
        exit 0
    fi
    cp -- "$retry_baseline" "$before"
    rm -f -- "$retry_file" "$retry_baseline"
    log "恢复执行第 $attempt 次重试。"
elif [[ "$dry_run" == 0 && "$retry_enabled" == 1 ]]; then
    if [[ -f "$after" ]]; then
        cp -- "$after" "$before"
    else
        printf '{}\n' > "$before"
    fi
fi

build_args=(--output "$html" --data-dir "$data_dir" --ai-summary-output "$work/ai-summary.json"
            --snapshot-output "$work/daily-snapshot.json")
guard_args=(--html "$html" --min-live-or-cached "$min_live")
publish_args=(--html "$html" --min-live-or-cached "$min_live" --branch "${MFCN_PUBLISH_BRANCH:-gh-pages}")
if [[ -n "${MFCN_REMOTE_URL:-}" ]]; then
    publish_args+=(--remote-url "$MFCN_REMOTE_URL")
else
    publish_args+=(--remote "${MFCN_REMOTE:-origin}")
fi
if [[ "$dry_run" == 1 ]]; then
    build_args+=(--no-save-state)
    publish_args+=(--dry-run)
else
    guard_args+=(--require-live)
    publish_args+=(--require-live)
    if [[ "${MFCN_INCLUDE_HEALTH:-0}" == 1 ]]; then
        publish_args+=(--include-health "$after")
    fi
fi
if [[ "$fixture" == 1 ]]; then
    build_args+=(--fixture)
fi

while true; do
    log '开始构建看板。'
    if ! "$python" -m scripts.build "${build_args[@]}"; then
        log '构建失败，线上页面继续使用上次发布的版本。'
        exit 1
    fi
    if [[ "$dry_run" != 0 || "$retry_enabled" != 1 ]]; then
        break
    fi
    next=$((attempt + 1))
    delay=$("$python" -m scripts.refresh_guard check-retry --before "$before" --after "$after" \
        --attempt "$next" --max-attempts "$retry_limit" --sources "$key_sources" --format delay)
    if [[ "$delay" == 0 ]]; then
        break
    fi
    # 为下一次采集与发布预留至少三分钟；超出预算由后续定时触发接续。
    if (( SECONDS + delay + 180 <= retry_budget )); then
        log "等待 $delay 秒后执行第 $next 次重试。"
        sleep "$delay"
        attempt=$next
    else
        cp -- "$before" "$state_dir/retry-baseline.new"
        mv -f -- "$state_dir/retry-baseline.new" "$retry_baseline"
        printf '%s %s\n' "$next" "$(( $(date +%s) + delay ))" > "$state_dir/retry-plan.new"
        mv -f -- "$state_dir/retry-plan.new" "$retry_file"
        log "第 $next 次重试最早在 $delay 秒后执行，交由下次定时触发，线上继续展示上次发布。"
        exit 75
    fi
done

"$python" -m scripts.refresh_guard validate-html "${guard_args[@]}"
if [[ -f "$work/ai-summary.json" ]]; then
    publish_args+=(--include-ai-summary "$work/ai-summary.json")
fi
"$python" -m scripts.publish_gh_pages "${publish_args[@]}"
if [[ "$dry_run" == 1 ]]; then
    published_html="$dist_dir/index.dry-run.html"
else
    published_html="$dist_dir/index.html"
fi
mv -f -- "$html" "$published_html"
if [[ "$archive_enabled" == 1 ]]; then
    archive_args=(--data-dir "$data_dir" --html "$published_html" --ai-summary "$work/ai-summary.json"
                  --snapshot "$work/daily-snapshot.json")
    if [[ "$dry_run" == 1 ]]; then
        archive_args+=(--dry-run)
    fi
    archive_command=("$python" -m scripts.archive_gdrive "${archive_args[@]}")
    if [[ -n "${INVOCATION_ID:-}" ]]; then
        # 在 systemd 的 15 分钟硬时限之前留出日志与退出时间。
        archive_seconds=$((890 - SECONDS))
        if (( archive_seconds <= 0 )); then
            log 'Google Drive 归档警告。即将达到服务时限，页面已完成发布或干跑，本次跳过归档。'
            exit 0
        fi
        archive_command=(timeout --kill-after=2s "${archive_seconds}s" "${archive_command[@]}")
    fi
    if ! "${archive_command[@]}"; then
        log 'Google Drive 归档警告。研究归档失败，页面已完成发布或干跑。'
    fi
fi
log '本次构建完成。'
