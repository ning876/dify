# Dify Web Dockerfile — 完整 build 路线 (走 SIT 上 Squid + Nexus)
#
# 策略: hardcode URL, 不依赖 ARG, 兼容 legacy builder.

FROM harbor.evebattery.com/docker-pull-public/node:22.22.1-alpine AS base
LABEL maintainer="takatost@gmail.com"

# Squid 代理 (SIT 上游 10.25.254.232:3128)
ENV http_proxy=http://10.25.254.232:3128 \
    https_proxy=http://10.25.254.232:3128 \
    no_proxy=localhost,127.0.0.1,10.5.66.31,harbor.evebattery.com,10.25.254.232

# Switch alpine repositories to aliyun mirror (走 Squid 出去)
RUN sed -i 's|https://dl-cdn.alpinelinux.org|https://mirrors.aliyun.com|g' /etc/apk/repositories

# Switch npm registry to Nexus npm-proxy
RUN npm config set registry http://10.5.66.31:8082/repository/npm-proxy/

RUN apk add --no-cache tzdata
# EVE Battery: avoid corepack (it bypasses npm config registry and goes to
# registry.npmjs.org directly, which is blocked by Squid). Install pnpm via
# npm instead so it uses the Nexus proxy set above.
RUN npm install -g pnpm@11.5.2 --no-audit --no-fund
ENV PNPM_HOME="/pnpm"
ENV PATH="$PNPM_HOME:$PATH"
ENV NEXT_PUBLIC_BASE_PATH=""


FROM base AS packages

WORKDIR /app

COPY package.json pnpm-lock.yaml pnpm-workspace.yaml /app/
COPY web/package.json /app/web/
COPY e2e/package.json /app/e2e/
COPY sdks/nodejs-client/package.json /app/sdks/nodejs-client/
COPY packages /app/packages

# corepack 已经替换为 npm install -g pnpm (上面 base 阶段), 不再需要 corepack install
# SIT: Nexus npm-proxy 偶尔 timeout (error 23), 提高 pnpm 网络超时 + 降低并发
ENV PNPM_NETWORK_TIMEOUT=300000
ENV PNPM_FETCH_TIMEOUT=300000
# --ignore-scripts 跳过 postinstall 脚本 (sharp/esbuild/@next/swc 等尝试拉 node 二进制)
RUN VITE_GIT_HOOKS=0 pnpm install --frozen-lockfile --child-concurrency=2 --network-concurrency=4 --fetch-timeout=300000 --fetch-retries=5 --fetch-retry-mintimeout=30000 --ignore-scripts


FROM base AS builder
WORKDIR /app
COPY --from=packages /app/ .
COPY . .

WORKDIR /app/web
ENV NODE_OPTIONS="--max-old-space-size=4096"
ENV pnpm_config_verify_deps_before_run=false
RUN pnpm build && pnpm build:vinext


FROM base AS production

ENV NODE_ENV=production
ENV EDITION=SELF_HOSTED
ENV DEPLOY_ENV=PRODUCTION
ENV CONSOLE_API_URL=http://127.0.0.1:5001
ENV APP_API_URL=http://127.0.0.1:5001
ENV MARKETPLACE_API_URL=https://marketplace.dify.ai
ENV MARKETPLACE_URL=https://marketplace.dify.ai
ENV PORT=3000
ENV EXPERIMENTAL_ENABLE_VINEXT=false
ENV NEXT_TELEMETRY_DISABLED=1
ENV TZ=UTC
RUN ln -s /usr/share/zoneinfo/${TZ} /etc/localtime \
    && echo ${TZ} > /etc/timezone

# Create non-root user
RUN dify_uid=1001 && \
    addgroup -S -g $dify_uid dify && \
    adduser -S -u $dify_uid -G dify -s /bin/ash -h /home/dify dify && \
    mkdir /app && \
    chown -R dify:dify /app

WORKDIR /app

COPY --from=builder --chown=dify:dify /app/web/public ./targets/next/web/public
COPY --from=builder --chown=dify:dify /app/web/.next/standalone ./targets/next/
COPY --from=builder --chown=dify:dify /app/web/.next/static ./targets/next/web/.next/static
COPY --from=builder --chown=dify:dify /app/web/dist/standalone ./targets/vinext

COPY --chown=dify:dify web/docker/entrypoint.sh ./entrypoint.sh
# legacy builder 不支持 --chmod, 后续 RUN chmod
USER root
RUN chmod 755 ./entrypoint.sh
USER dify

ENV COMMIT_SHA=local-dev

USER dify
EXPOSE 3000
ENTRYPOINT ["/bin/sh", "./entrypoint.sh"]