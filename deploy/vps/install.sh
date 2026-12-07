#!/usr/bin/env bash
set -euo pipefail

app_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd -- "$app_dir"
python=${PYTHON_BIN:-python3}

"$python" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else "需要 Python 3.12 或更新版本")'
if [[ ! -x .venv/bin/python ]]; then
    "$python" -m venv .venv
fi
.venv/bin/python -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else "现有虚拟环境需要 Python 3.12 或更新版本")'
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
mkdir -p -- "${DATA_DIR:-"$app_dir/data"}" "$app_dir/dist"
chmod u+x deploy/vps/install.sh deploy/vps/run-hourly.sh

printf '%s\n' \
    '虚拟环境和数据目录已准备完成。通过以下命令做首次离线演练：' \
    'DRY_RUN=1 MFCN_BUILD_FIXTURE=1 bash deploy/vps/run-hourly.sh' \
    '确认服务账号、安装路径与发布凭据之后，安装并启用定时器：' \
    'sudo install -m 0644 deploy/vps/market-fragility-cn.{service,timer} /etc/systemd/system/' \
    'sudo systemctl daemon-reload' \
    'sudo systemctl enable --now market-fragility-cn.timer'
