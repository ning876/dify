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

# Install uv (从 GitHub release 拉预编译二进制; aliyun pypi mirror 不镜像 uv)
ENV UV_VERSION=0.5.11
RUN curl -fsSL --max-time 120 --retry 3 \
        -o /tmp/uv.tar.gz \
        https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/uv-x86_64-unknown-linux-musl.tar.gz \
    && tar -xzf /tmp/uv.tar.gz -C /usr/local/bin --strip-components=1 \
    && rm /tmp/uv.tar.gz \
    && uv --version


FROM base AS packages

# Switch apt sources to Nexus debian-bookworm proxy
RUN cat > /etc/apt/sources.list.d/debian.sources <<'EOF'
Types: deb
URIs: http://10.5.66.31:8082/repository/apt-proxy-debian-bookworm
Suites: bookworm bookworm-updates
Components: main
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
EOF

RUN apt-get update -o Acquire::Retries=5 -o Acquire::http::Timeout=120 \
    && apt-get install -y --no-install-recommends --fix-missing \
          git g++ \
          libmpfr-dev libmpc-dev

# Install Python dependencies
COPY api/pyproject.toml api/uv.lock ./
COPY api/providers ./providers
COPY dify-agent/pyproject.toml dify-agent/README.md /app/dify-agent/
COPY dify-agent/src /app/dify-agent/src
# Use Nexus pypi proxy for uv
ENV UV_INDEX_URL=http://10.5.66.31:8082/repository/pypi-aliyun-proxy/simple/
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

# Use Nexus debian-bookworm for apt-get update
RUN cat > /etc/apt/sources.list.d/debian.sources <<'EOF'
Types: deb
URIs: http://10.5.66.31:8082/repository/apt-proxy-debian-bookworm
Suites: bookworm bookworm-updates
Components: main
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
EOF

ENV NODE_MAJOR=22
ENV NODE_PACKAGE_VERSION=22.21.0-1nodesource1
ENV NODESOURCE_KEY_FPR=6F71F525282841EEDAF851B42F59B5F99B1BE0B4

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        gnupg \
    && mkdir -p /etc/apt/keyrings \
    && curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key -o /tmp/nodesource.gpg \
    && gpg --show-keys --with-colons /tmp/nodesource.gpg \
        | awk -F: '/^fpr:/ {print $10}' \
        | grep -Fx "${NODESOURCE_KEY_FPR}" \
    && gpg --dearmor -o /etc/apt/keyrings/nodesource.gpg /tmp/nodesource.gpg \
    && rm -f /tmp/nodesource.gpg \
    && echo "deb [signed-by=/etc/apt/keyrings/nodesource.gpg] https://deb.nodesource.com/node_${NODE_MAJOR}.x nodistro main" \
        > /etc/apt/sources.list.d/nodesource.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
        nodejs=${NODE_PACKAGE_VERSION} \
        libgmp-dev libmpfr-dev libmpc-dev \
        expat libldap-2.5-0=2.5.13+dfsg-5 perl libsqlite3-0=3.40.1-2+deb12u2 zlib1g=1:1.2.13.dfsg-1 \
        fonts-noto-cjk \
        media-types \
        libmagic1 \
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
COPY --chown=dify:dify --chmod=755 api/docker/entrypoint.sh /entrypoint.sh

ENV COMMIT_SHA=local-dev
ENV NLTK_DATA=/usr/local/share/nltk_data

USER dify
ENTRYPOINT ["/bin/bash", "/entrypoint.sh"]