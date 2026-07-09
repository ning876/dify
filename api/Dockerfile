# Dify API Dockerfile — 完整 build 路线 (走 SIT 上 Squid + Nexus)
#
# 策略: hardcode URL, 不依赖 ARG, 兼容 legacy builder.
#
# 用法:
#   docker build -f api/Dockerfile -t harbor.evebattery.com/amtg/dify/api:dev-full .

FROM harbor.evebattery.com/docker-pull-public/python:3.12-slim-bookworm AS base

# Squid 代理 (SIT 上游 10.25.254.232:3128)
ENV http_proxy=http://10.25.254.232:3128 \
    https_proxy=http://10.25.254.232:3128 \
    no_proxy=localhost,127.0.0.1,10.5.66.31,harbor.evebattery.com,10.25.254.232

WORKDIR /app/api

# Install curl (slim 镜像不带) + ca-certificates + build tools, 走 Squid 出 debian 官方
RUN apt-get update -o Acquire::http::Timeout=300 -o Acquire::Retries=3 \
    && apt-get install -y --no-install-recommends \
        curl ca-certificates \
        git g++ \
        libmpfr-dev libmpc-dev \
    && rm -rf /var/lib/apt/lists/*

# Install uv (预下载到 build context, Squid 出 GitHub release 太慢)
# 预下载命令: curl -fL --proxy http://10.25.254.232:3128 -o uv-0.5.11-x86_64-unknown-linux-musl.tar.gz https://github.com/astral-sh/uv/releases/download/0.5.11/uv-x86_64-unknown-linux-musl.tar.gz
COPY uv-0.5.11-x86_64-unknown-linux-musl.tar.gz /tmp/uv.tar.gz
RUN tar -xzf /tmp/uv.tar.gz -C /usr/local/bin --strip-components=1 \
    && rm /tmp/uv.tar.gz \
    && uv --version


FROM base AS packages

# Install Python dependencies (build tools 已在 base 阶段装好)
COPY api/pyproject.toml api/uv.lock ./
COPY api/providers ./providers
COPY dify-agent/pyproject.toml dify-agent/README.md /app/dify-agent/
COPY dify-agent/src /app/dify-agent/src
# 走 pypi.org (Squid 出) — Nexus pypi-aliyun-proxy 缺 setuptools 等基础包
ENV UV_INDEX_URL=https://pypi.org/simple/
RUN uv sync --frozen --no-dev --no-editable


FROM base AS production

ENV FLASK_APP=app.py
ENV EDITION=SELF_HOSTED
ENV DEPLOY_ENV=PRODUCTION
ENV CONSOLE_API_URL=http://127.0.0.1:5001
ENV CONSOLE_WEB_URL=http://127.0.0.1:3000
ENV SERVICE_API_URL=http://127.0.0.1:5001
ENV APP_WEB_URL=http://127.0.0.1:3000
ENV TZ=UTC
ENV LANG=en_US.UTF-8
ENV LC_ALL=en_US.UTF-8
ENV PYTHONIOENCODING=utf-8

EXPOSE 5001
WORKDIR /app/api

# Create non-root user
RUN dify_uid=1001 && \
    groupadd -r -g $dify_uid dify && \
    useradd -r -u $dify_uid -g $dify_uid -s /bin/bash dify && \
    chown -R dify:dify /app

# apt 沿用 base 阶段 (走 deb.debian.org 走 Squid, Nexus proxy 缺包)

ENV NODE_MAJOR=22
# nodejs 预下载到 build context, 因为 SIT Squid 把整个 deb.nodesource.com 域 block 了
# 预下载: curl -fL -o node-v22.21.0-linux-x64.tar.xz https://nodejs.org/dist/v22.21.0/node-v22.21.0-linux-x64.tar.xz
COPY node-v22.21.0-linux-x64.tar.xz /tmp/node.tar.xz

RUN apt-get update -o Acquire::http::Timeout=120 -o Acquire::Retries=5 \
        -o Acquire::https::Timeout=120 -o Acquire::https::Retries=5 \
        -o Acquire::ForceIPv4=true \
    && apt-get install -y --no-install-recommends \
        -o Acquire::http::Timeout=120 -o Acquire::Retries=5 \
        -o Acquire::https::Timeout=120 -o Acquire::https::Retries=5 \
        ca-certificates \
        xz-utils \
        libgmp-dev libmpfr-dev libmpc-dev \
        expat libldap-2.5-0=2.5.13+dfsg-5 perl libsqlite3-0=3.40.1-2+deb12u2 zlib1g=1:1.2.13.dfsg-1 \
        fonts-noto-cjk \
        media-types \
        libmagic1 \
    # 解压 nodejs 二进制到 /usr/local
    && tar -xJf /tmp/node.tar.xz -C /usr/local \
    && ln -sf /usr/local/node-v22.21.0-linux-x64/bin/node /usr/local/bin/node \
    && ln -sf /usr/local/node-v22.21.0-linux-x64/bin/npm /usr/local/bin/npm \
    && ln -sf /usr/local/node-v22.21.0-linux-x64/bin/npx /usr/local/bin/npx \
    && rm -f /tmp/node.tar.xz \
    && node --version && npm --version \
    && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*

# Copy Python environment and packages
ENV VIRTUAL_ENV=/app/api/.venv
COPY --from=packages --chown=dify:dify ${VIRTUAL_ENV} ${VIRTUAL_ENV}
ENV PATH="${VIRTUAL_ENV}/bin:${PATH}"

# Download nltk data
RUN mkdir -p /usr/local/share/nltk_data \
    && NLTK_DATA=/usr/local/share/nltk_data python -c "import nltk; nltk.download('punkt'); nltk.download('averaged_perceptron_tagger'); nltk.download('stopwords')" \
    && chmod -R 755 /usr/local/share/nltk_data

ENV TIKTOKEN_CACHE_DIR=/app/api/.tiktoken_cache

RUN python -c "import tiktoken; tiktoken.encoding_for_model('gpt2')" \
    && chown -R dify:dify ${TIKTOKEN_CACHE_DIR}

# Copy source code
COPY --chown=dify:dify api /app/api/
COPY --chown=dify:dify api/docker/entrypoint.sh /entrypoint.sh
# legacy builder 不支持 --chmod, 后续 RUN chmod
USER root
RUN chmod 755 /entrypoint.sh
USER dify

ENV COMMIT_SHA=local-dev
ENV NLTK_DATA=/usr/local/share/nltk_data

USER dify
ENTRYPOINT ["/bin/bash", "/entrypoint.sh"]
