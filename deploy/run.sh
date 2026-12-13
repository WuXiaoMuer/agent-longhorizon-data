#!/usr/bin/env bash
# =============================================================================
# Firmware Trace · 一键启动脚本
#
# 用途：在离线评测环境中，一条命令拉起整个作品
#   1. 检查依赖
#   2. 启动自建 SGLang 推理服务
#   3. 用 SGLang 驱动 Agent 执行嵌入式长程任务
#   4. 校验断言，输出轨迹
#
# 设计约束：
#   - 全程离线，不依赖任何外部 API
#   - 模型推理由本机自建的服务完成
#   - 权重从本地目录读取，不在启动时下载
#
# 用法：
#   ./run.sh              # 完整流程（SGLang + Agent + 校验）
#   ./run.sh --offline    # 不启动 SGLang，用已有轨迹回放（无 GPU 时演示用）
#   ./run.sh --serve-only # 只启动 SGLang 服务
# =============================================================================
set -euo pipefail

# 定位项目根：本脚本在 deploy/ 下，仓库根在其上一级
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -d "$SCRIPT_DIR/runner" ]; then
  REPO_ROOT="$SCRIPT_DIR"
else
  REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
fi
cd "$REPO_ROOT"

# ---------- 可配置项 ----------
SGLANG_HOST="${SGLANG_HOST:-127.0.0.1}"
SGLANG_PORT="${SGLANG_PORT:-30000}"
MODEL_PATH="${MODEL_PATH:-/models/Qwen4-35B-A3B}"
MODEL_NAME="${MODEL_NAME:-qwen4-35b-a3b}"
TASK_FILE="${TASK_FILE:-tasks/embedded/uart-baud-fix/task.yaml}"
TRACE_OUT="${TRACE_OUT:-traces/latest.json}"
SGLANG_LOG="${SGLANG_LOG:-logs/sglang.log}"
EXPORT_DATA="${EXPORT_DATA:-0}"        # 1 = 执行后导出数据集
EXPORT_DIR="${EXPORT_DIR:-exports}"    # 导出目录
# ------------------------------

MODE="full"
for arg in "$@"; do
  case "$arg" in
    --offline)    MODE="offline" ;;
    --serve-only) MODE="serve-only" ;;
    --export)     EXPORT_DATA=1 ;;
    --help|-h)
      sed -n '2,26p' "$0"
      exit 0
      ;;
    *) echo "未知参数: $arg" >&2; exit 1 ;;
  esac
done

log()  { printf '\033[36m[FirmwareTrace]\033[0m %s\n' "$*"; }
ok()   { printf '\033[32m  ✓\033[0m %s\n' "$*"; }
warn() { printf '\033[33m  !\033[0m %s\n' "$*"; }
die()  { printf '\033[31m  ✗\033[0m %s\n' "$*" >&2; exit 1; }

# 统一 python 解释器：Windows 上 python3 可能是 WindowsApps 的空壳占位符
PY=""
for cand in python3 python; do
  if command -v "$cand" >/dev/null 2>&1; then
    if "$cand" -c "import sys" >/dev/null 2>&1; then
      PY="$cand"
      break
    fi
  fi
done
[ -n "$PY" ] || die "未找到可用的 python 解释器"

# =============================================================================
# Step 0 · 依赖检查
# =============================================================================
log "检查依赖"

ok "python: $($PY --version 2>&1)"

command -v make >/dev/null 2>&1 || warn "未找到 make，编译类断言将不可用"
command -v cc   >/dev/null 2>&1 || command -v gcc >/dev/null 2>&1 \
  || warn "未找到 C 编译器，编译类断言将不可用"

$PY -c "import yaml" 2>/dev/null || \
  warn "未安装 PyYAML（pip install pyyaml），任务定义解析可能失败"

# SGLang 可选性检查
if $PY -c "import sglang" 2>/dev/null; then
  ok "sglang 已安装"
  HAVE_SGLANG=1
else
  warn "未安装 sglang（pip install 'sglang[all]'）"
  HAVE_SGLANG=0
fi

# 权重检查
if [ -d "$MODEL_PATH" ]; then
  ok "模型权重: $MODEL_PATH"
else
  warn "模型权重目录不存在: $MODEL_PATH（请预先下载并挂载）"
fi

# =============================================================================
# Step 1 · 启动 SGLang 服务
# =============================================================================
start_sglang() {
  log "启动 SGLang 服务: $SGLANG_HOST:$SGLANG_PORT"

  mkdir -p "$(dirname "$SGLANG_LOG")"

  if [ "$HAVE_SGLANG" != "1" ]; then
    die "未安装 sglang，无法启动推理服务"
  fi

  # 后台拉起服务，等待健康检查通过
  nohup $PY -m sglang.launch_server \
    --model-path "$MODEL_PATH" \
    --served-model-name "$MODEL_NAME" \
    --host "$SGLANG_HOST" \
    --port "$SGLANG_PORT" \
    --tp 1 \
    > "$SGLANG_LOG" 2>&1 &
  SGLANG_PID=$!
  echo "$SGLANG_PID" > .sglang.pid
  ok "SGLang PID=$SGLANG_PID，日志: $SGLANG_LOG"

  # 健康检查：最多等 300 秒
  log "等待服务就绪（最多 300 秒）"
  for i in $(seq 1 300); do
    if curl -sf "http://$SGLANG_HOST:$SGLANG_PORT/health" >/dev/null 2>&1; then
      ok "服务就绪（用时 ${i} 秒）"
      return 0
    fi
    if ! kill -0 "$SGLANG_PID" 2>/dev/null; then
      die "SGLang 进程已退出，请查看 $SGLANG_LOG"
    fi
    sleep 1
  done
  die "服务在 300 秒内未就绪，请查看 $SGLANG_LOG"
}

stop_sglang() {
  if [ -f .sglang.pid ]; then
    local pid
    pid="$(cat .sglang.pid)"
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      ok "已停止 SGLang (PID=$pid)"
    fi
    rm -f .sglang.pid
  fi
}
trap stop_sglang EXIT

case "$MODE" in
  serve-only)
    start_sglang
    log "服务已就绪，按 Ctrl-C 退出"
    # 保持前台运行
    tail -f "$SGLANG_LOG"
    exit 0
    ;;
  full)
    start_sglang
    ;;
  offline)
    warn "离线回放模式：使用已有轨迹，不启动 SGLang"
    ;;
esac

# =============================================================================
# Step 2 · 装载任务并执行 Agent
# =============================================================================
log "装载任务: $TASK_FILE"
[ -f "$TASK_FILE" ] || die "任务文件不存在: $TASK_FILE"

mkdir -p "$(dirname "$TRACE_OUT")" logs

if [ "$MODE" = "offline" ]; then
  log "回放已有轨迹"
  if [ -f "$TRACE_OUT" ]; then
    $PY -m runner.cli show "$TRACE_OUT"
  else
    die "离线模式需要已有轨迹文件: $TRACE_OUT"
  fi
else
  log "执行 Agent 长程任务"

  export SGLANG_BASE_URL="http://$SGLANG_HOST:$SGLANG_PORT/v1"
  export SGLANG_MODEL="$MODEL_NAME"

  $PY -m runner.cli run "$TASK_FILE" \
    --agent sglang \
    --sglang-base-url "$SGLANG_BASE_URL" \
    --sglang-model "$MODEL_NAME" \
    --out "$TRACE_OUT"
fi

# =============================================================================
# Step 3 · 校验与展示
# =============================================================================
log "校验结果"

if [ -f "$TRACE_OUT" ]; then
  VERDICT="$($PY - "$TRACE_OUT" <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    data = json.load(fh)
print(data.get("verdict", "UNKNOWN"))
PY
)"
  case "$VERDICT" in
    PASS)    ok "判定: PASS" ;;
    FAIL)    warn "判定: FAIL（这是预期行为之一，no-op agent 应当失败）" ;;
    ENV_FAULT) die "判定: ENV_FAULT（环境故障）" ;;
    *)       die "判定: $VERDICT" ;;
  esac
  log "轨迹已保存: $TRACE_OUT"
else
  die "未生成轨迹文件"
fi

# =============================================================================
# Step 4 · 导出数据集（可选）
# =============================================================================
if [ "$EXPORT_DATA" = "1" ]; then
  log "导出数据集到 $EXPORT_DIR"
  $PY -m runner.exporter_cli --agent fix --out "$EXPORT_DIR"
  ok "导出完成: $EXPORT_DIR"
fi

log "完成"
