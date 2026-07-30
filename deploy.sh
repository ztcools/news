#!/usr/bin/env bash
# ==============================================================================
# Frontier · 一键部署脚本
#
#   bash deploy.sh            # 生产部署（默认）
#   bash deploy.sh --dev      # 本地开发（热重载）
#   bash deploy.sh --rebuild  # 强制无缓存重建镜像
#
# 幂等：可重复执行。已存在的数据卷不会被触碰。
# ==============================================================================
set -Eeuo pipefail

cd "$(dirname "$0")"

C_RED=$'\033[31m'; C_GRN=$'\033[32m'; C_YEL=$'\033[33m'; C_DIM=$'\033[2m'; C_RST=$'\033[0m'
info() { echo "${C_GRN}▸${C_RST} $*"; }
warn() { echo "${C_YEL}▸${C_RST} $*"; }
die()  { echo "${C_RED}✗ $*${C_RST}" >&2; exit 1; }

MODE=prod
BUILD_ARGS=()
for arg in "$@"; do
  case "$arg" in
    --dev)     MODE=dev ;;
    --prod)    MODE=prod ;;
    --rebuild) BUILD_ARGS+=(--no-cache) ;;
    *) die "未知参数：$arg" ;;
  esac
done

# ------------------------------------------------------------------ 前置检查
command -v docker >/dev/null || die "未安装 docker"
docker compose version >/dev/null 2>&1 || die "需要 docker compose v2"

if [[ ! -f .env ]]; then
  warn ".env 不存在，从模板创建"
  cp .env.example .env
  die "请先编辑 .env 填写 ★ 必填项（POSTGRES_PASSWORD / SECRET_KEY / ADMIN_PASSWORD），然后重新执行"
fi

# 校验必填项没留默认值
set -a; # shellcheck disable=SC1091
source .env; set +a
for var in POSTGRES_PASSWORD SECRET_KEY ADMIN_PASSWORD; do
  val="${!var:-}"
  [[ -n "$val" ]] || die ".env 缺少 $var"
  [[ "$val" != change-me* ]] || die ".env 中 $var 仍是模板默认值，请改成真实强口令"
done
[[ ${#SECRET_KEY} -ge 32 ]] || die "SECRET_KEY 至少 32 字符（openssl rand -hex 32）"

# 2C4G 机器提前建 swap，防止构建 Next.js 时 OOM
mem_mb=$(awk '/MemTotal/ {printf "%d", $2/1024}' /proc/meminfo 2>/dev/null || echo 9999)
swap_mb=$(awk '/SwapTotal/ {printf "%d", $2/1024}' /proc/meminfo 2>/dev/null || echo 0)
if (( mem_mb < 4500 && swap_mb < 1024 )); then
  warn "内存 ${mem_mb}MB 且 swap 不足 1GB — 前端构建阶段可能 OOM。"
  warn "建议先执行： sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile"
fi

# ------------------------------------------------------------------ 部署
if [[ "$MODE" == prod ]]; then
  COMPOSE=(docker compose -f docker-compose.yml)
  info "生产模式部署"
else
  COMPOSE=(docker compose)
  info "开发模式部署（热重载）"
fi

info "校验编排文件"
"${COMPOSE[@]}" config -q

info "构建镜像${BUILD_ARGS[*]:+（${BUILD_ARGS[*]}）}"
"${COMPOSE[@]}" build "${BUILD_ARGS[@]+"${BUILD_ARGS[@]}"}"

info "启动服务（数据库迁移由 backend 容器自动执行）"
"${COMPOSE[@]}" up -d --remove-orphans

# ------------------------------------------------------------------ 等待就绪
info "等待后端健康检查通过"
for i in $(seq 1 60); do
  status=$("${COMPOSE[@]}" ps --format json backend 2>/dev/null \
            | grep -o '"Health":"[a-z]*"' | head -1 | cut -d'"' -f4 || true)
  [[ "$status" == healthy ]] && { info "后端就绪"; break; }
  if [[ $i -eq 60 ]]; then
    warn "后端 120s 内未就绪，最近日志："
    "${COMPOSE[@]}" logs --tail=60 backend
    die "部署未完成"
  fi
  sleep 2
done

# ------------------------------------------------------------------ 清理与汇总
info "清理悬空镜像"
docker image prune -f >/dev/null 2>&1 || true

echo
"${COMPOSE[@]}" ps
echo
docker stats --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}" 2>/dev/null || true
echo
info "部署完成"
echo "${C_DIM}  站点   ${PUBLIC_BASE_URL:-http://localhost}"
echo "  后台   ${PUBLIC_BASE_URL:-http://localhost}/admin   （账号 ${ADMIN_USERNAME:-admin}）"
echo "  下一步 进入后台「Agent 配置」填入 LLM 网关与 API Key，平台才会开始撰稿${C_RST}"
