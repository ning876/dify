#!/usr/bin/env bash
#
# Dify SIT 部署脚本
# 由 .gitlab-ci.yml deploy:sit 阶段 ssh 上来执行, 也可手工执行
#
# 行为:
#   1. cd /opt/dify, git pull 最新 dev 分支
#   2. 校验 IMAGE_TAG (默认从环境变量取, fallback 到 git HEAD SHA)
#   3. docker compose pull api worker worker_beat api_websocket web (SIT 默认)
#   4. docker compose up -d
#   5. 跑 flask db upgrade
#
# 前置:
#   - /opt/dify 已经是 git 仓库 (git clone 到此)
#   - docker compose v2 已在 PATH
#   - 当前用户能 sudo docker / 写入 /opt/dify
#
set -euo pipefail

DEPLOY_DIR="${DEPLOY_DIR:-/opt/dify}"
COMPOSE_FILE="$DEPLOY_DIR/docker/docker-compose.yaml"
IMAGE_BASE="${IMAGE_BASE:-harbor.evebattery.com/amtg/dify}"
IMAGE_TAG="${IMAGE_TAG:-}"

# ---------- 0. 前置校验 ----------
if [[ ! -d "$DEPLOY_DIR/.git" ]]; then
    echo "[deploy] ERROR: $DEPLOY_DIR 不是 git 仓库, 请先 git clone"
    exit 1
fi
if ! command -v docker >/dev/null 2>&1; then
    echo "[deploy] ERROR: docker 未安装"
    exit 1
fi

# v1/v2 compose 兼容
if docker compose version >/dev/null 2>&1; then
    COMPOSE=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
    COMPOSE=(docker-compose)
else
    echo "[deploy] ERROR: 未找到 docker compose v1/v2"
    exit 1
fi

# ---------- 1. 同步代码 ----------
cd "$DEPLOY_DIR"
echo "[deploy] pulling latest dev..."
git fetch origin dev
git reset --hard origin/dev

# 若未传 IMAGE_TAG, 用 git HEAD 的短 SHA
if [[ -z "$IMAGE_TAG" ]]; then
    IMAGE_TAG=$(git rev-parse --short HEAD)
fi
echo "[deploy] using IMAGE_TAG=$IMAGE_TAG"

# ---------- 2. docker compose pull ----------
# DIFY_IMAGE_TAG 是占位变量, 会被 docker compose 解析成 ${DIFY_IMAGE_TAG:-dev}
# 我们直接用 CLI 变量覆盖, 不去改 compose 文件
echo "[deploy] pulling images..."

# 默认 profile: api / worker / worker_beat / web / 它们的依赖
"${COMPOSE[@]}" -f "$COMPOSE_FILE" pull \
    api worker worker_beat web

# api_websocket 走 collaboration profile, 默认不开; 如果启用了再拉
if "${COMPOSE[@]}" -f "$COMPOSE_FILE" --profile collaboration config >/dev/null 2>&1; then
    "${COMPOSE[@]}" -f "$COMPOSE_FILE" pull api_websocket || true
fi

# ---------- 3. docker compose up ----------
echo "[deploy] restarting services..."
DIFY_IMAGE_TAG="$IMAGE_TAG" "${COMPOSE[@]}" -f "$COMPOSE_FILE" up -d \
    api worker worker_beat web

# ---------- 4. migration ----------
echo "[deploy] running flask db upgrade..."
DIFY_IMAGE_TAG="$IMAGE_TAG" "${COMPOSE[@]}" -f "$COMPOSE_FILE" exec -T api \
    flask db upgrade || {
        echo "[deploy] WARNING: flask db upgrade failed, 请手工排查"
        # 不直接 exit, 让运维看到服务状态
    }

# ---------- 5. 健康检查 (可选) ----------
echo "[deploy] waiting 10s for api to settle..."
sleep 10

API_STATUS=$("${COMPOSE[@]}" -f "$COMPOSE_FILE" ps api --format json 2>/dev/null \
    | python3 -c "import json,sys; d=json.load(sys.stdin); print(d[0]['Health'] if d else 'no-api')" \
    2>/dev/null || echo "unknown")

echo "[deploy] api health: $API_STATUS"
echo "[deploy] done. IMAGE_TAG=$IMAGE_TAG"