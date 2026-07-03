# Dify 自托管二次开发笔记

> 本文档记录对 Dify 源码做二次开发 / 私有化定制时需要掌握的关键事实、改造思路与可落地的操作清单。
> 适用对象：负责在公司内网部署 Dify、并对前端（`web/`）或后端（`api/`）做改动的工程师。
> 编写日期：2026-07-04，基于仓库 commit `c4a8d79be`（Dify 1.14.2）。

## 目录

- [一、镜像体系与构建边界](#一镜像体系与构建边界)
- [二、docker-compose 默认启动集](#二docker-compose-默认启动集)
- [三、`web/` 镜像构建详解](#三web-镜像构建详解)
- [四、`web/` 目录结构与改造热区](#四web-目录结构与改造热区)
- [五、License 解读与白标路线](#五license-解读与白标路线)
- [六、多 Workspace 能力](#六多-workspace-能力)
- [七、用户与角色管理改造](#七用户与角色管理改造)
- [八、Makefile 跑法与工具链](#八makefile-跑法与工具链)
- [九、变更影响速查表](#九变更影响速查表)

---

## 一、镜像体系与构建边界

### 1.1 源码改动后需要重 build 的镜像（5 个）

| 镜像 | 复用 service | 触发重 build 的源码目录 | 是否需重 build |
|---|---|---|---|
| `langgenius/dify-api:1.14.2` | `api` / `api_websocket` / `worker` / `worker_beat`（4 个 service 共用） | `/api` + `/dify-agent` + `/api/providers` | ✅ |
| `langgenius/dify-web:1.14.2` | `web` | `/web` + `/packages/*` + 根 monorepo 配置 | ✅ |
| `langgenius/dify-sandbox:0.2.15` | `sandbox` | 独立仓库（主仓内无 Dockerfile） | ❌（一般不动） |
| `langgenius/dify-plugin-daemon:0.6.1-local` | `plugin_daemon` | 独立仓库 | ❌（一般不动） |
| `./couchbase-server`（`build:`） | `couchbase-server` | `docker/couchbase-server/` | ⚠️ 仅该目录改时 |

### 1.2 关键事实

- `api` 镜像被 **4 个 service 复用**，靠 `MODE` 环境变量（`api` / `worker` / `beat`）切入口。
- 重 build 一次 `dify-api` 镜像 = 同时刷新 4 个 service。
- `dify-sandbox` 和 `dify-plugin-daemon` 是**独立仓库**（不在本仓），日常主仓源码改动不触发。
- 中间件镜像（postgres / redis / weaviate / milvus / nginx / ssrf_proxy 等）走 `image:` 拉官方，源码改动**不触发**重 build。

### 1.3 改造检查清单

- [ ] 改 `/api` 或 `/dify-agent` → 重 build `dify-api`
- [ ] 改 `/web` 或 `/packages/*` → 重 build `dify-web`
- [ ] 改 `pnpm-lock.yaml` → 必须先本地 `pnpm install` 验证 lockfile 同步
- [ ] 改 `web/Dockerfile` / `web/Dockerfile.dockerignore` → 全阶段重 build
- [ ] 改 `docker/couchbase-server/` → 该目录独立 build
- [ ] 改中间件配置（`docker/.env`、`docker-compose.yaml`）→ **不需要重 build**，重启容器即可

---

## 二、docker-compose 默认启动集

### 2.1 默认 profile 控制

```bash
# docker/.env.example:263
COMPOSE_PROFILES=${VECTOR_STORE:-weaviate},${DB_TYPE:-postgresql},collaboration
```

### 2.2 默认启动的 13 个 service

| Service | 镜像 | 角色 | 启动条件 |
|---|---|---|---|
| `init_permissions` | `busybox:latest` | 一次性 chown `/app/api/storage` | 无 profile |
| `api` | `langgenius/dify-api:1.14.2` | 后端 Flask API（`MODE=api`） | 无 profile |
| `api_websocket` | `langgenius/dify-api:1.14.2` | 协作 WebSocket（gevent worker） | `profiles: [collaboration]` |
| `worker` | `langgenius/dify-api:1.14.2` | Celery worker | 无 profile |
| `worker_beat` | `langgenius/dify-api:1.14.2` | Celery beat 调度器 | 无 profile |
| `web` | `langgenius/dify-web:1.14.2` | Next.js 前端 | 无 profile |
| `db_postgres` | `postgres:15-alpine` | 关系库 | `profiles: [postgresql]` |
| `redis` | `redis:6-alpine` | 缓存 / Celery broker | 无 profile |
| `sandbox` | `langgenius/dify-sandbox:0.2.15` | 代码执行沙箱 | 无 profile |
| `plugin_daemon` | `langgenius/dify-plugin-daemon:0.6.1-local` | 插件守护进程 | 无 profile |
| `ssrf_proxy` | `ubuntu/squid:latest` | Squid 反向代理 | 无 profile |
| `nginx` | `nginx:latest` | 反向代理 | 无 profile |
| `weaviate` | `semitechnologies/weaviate:1.27.0` | 向量库 | `profiles: [weaviate]` |

### 2.3 关键 service 详解

#### `init_permissions`

- 用 `busybox` 跑一行 shell，给 `volumes/app/storage` 改 UID/GID 为 1001。
- `restart: "no"` + 写 `.init_permissions` 标记文件，**幂等**。
- `api` / `worker` / `worker_beat` 都 `depends_on: service_completed_successfully`。

#### `api_websocket`

- **同 `api` 镜像**，靠环境变量切到 `GeventWebSocketWorker`。
- 把 workflow 多人协作的 WebSocket 长连接从主 `api` 摘出，避免阻塞普通 HTTP。
- 由 `collaboration` profile 控制：默认开；若 `ENABLE_COLLABORATION_MODE=false` 则 `api` 自身用 socketio 兜底。
- nginx 入口：`NGINX_SOCKET_IO_UPSTREAM=api_websocket:5001`。

#### `worker`

- 跑 Celery worker，消费 `dataset` / `workflow` / `mail` / `trigger` / `pipeline` / `plugin` / `retention` 等队列。
- 强依赖 `redis`（broker）。
- 健康检查默认关（`disable: true`），因为 gevent 下 `inspect ping` 不稳定。

#### `worker_beat`

- Celery beat 调度器，**只负责定时触发，不执行任务**。
- 用 redis 分布式锁保证集群中只有一个在调度，**禁止多实例启动**。
- 典型任务：数据清理、过期会话归档、定时 trigger、邮件重发。

#### `ssrf_proxy`

- Squid 反向代理 + ACL 白名单，**所有出网 HTTP 强制走它**。
- 容器加入 `ssrf_proxy_network`（`internal: true` 网桥），物理上封死 SSRF。
- sandbox 用：`HTTP_PROXY=http://ssrf_proxy:3128`。
- 端口 `8194` 是 sandbox 反向代理端口，隔离 sandbox 真实网络。

### 2.4 最小化裁剪

```bash
# 关掉独立 WebSocket（api 自带 socketio 兜底）
ENABLE_COLLABORATION_MODE=false
COMPOSE_PROFILES=weaviate,postgresql     # 去掉 ,collaboration
```

其他 profile 化组件默认不启动，不动即可。

---

## 三、`web/` 镜像构建详解

### 3.1 构建命令

```makefile
# Makefile:153-156
build-web:
    docker build -f web/Dockerfile -t $(WEB_IMAGE):$(VERSION) .
```

**关键点：构建上下文是 monorepo 根（`.`），不是 `web/`**。

### 3.2 Dockerfile 4 阶段拆解

```
base (node:22.22.1-alpine)         ← 共享基础层
   │
   ├── packages                      ← 装依赖（独立 stage 缓存 node_modules）
   │     COPY: 根 package.json / pnpm-lock.yaml / pnpm-workspace.yaml
   │            web/package.json / e2e/package.json / sdks/nodejs-client/package.json
   │            packages/**
   │     RUN: corepack install → pnpm install --frozen-lockfile
   │
   ├── builder                       ← 编译产物
   │     COPY --from=packages /app/.  ← 复用 node_modules
   │     COPY . .                     ← 整库源代码
   │     RUN pnpm build && pnpm build:vinext
   │
   └── production                    ← 极简运行时
         COPY .next/standalone, .next/static, public, dist/standalone
         ENTRYPOINT web/docker/entrypoint.sh
         USER dify (uid 1001)
```

### 3.3 改动不同位置的 build 影响

| 改动位置 | 触发的重 build 阶段 | 备注 |
|---|---|---|
| `web/app/**`、`web/components/**` 等业务代码 | `builder` + `production` | |
| `web/package.json`（deps/scripts） | `packages` 整层失效 | `pnpm-lock.yaml` 必须同步 |
| 根 `package.json` / `pnpm-workspace.yaml` / `pnpm-lock.yaml` | `packages` 整层失效 | |
| `packages/**`（monorepo 共享包） | `builder` | |
| `web/next.config.ts` | `builder` | |
| `web/Dockerfile` 本身 | 全部 | |
| `web/Dockerfile.dockerignore` / 根 `.dockerignore` | **不会**自动重 build | 需 `--no-cache` 或清 build cache |
| `web/docker/entrypoint.sh` | `production` | |

### 3.4 构建环境需求

| 类别 | 需求 |
|---|---|
| Docker | ≥ BuildKit（推荐），4 核 8G 起步 |
| Node | 22.22.1-alpine（基础镜像内置，host 不需要装） |
| 包管理 | pnpm via corepack（读根 `package.json` 的 `packageManager` 字段） |
| Lockfile | `pnpm-lock.yaml` 必须和 `package.json` 一致；不一致 `--frozen-lockfile` 直接 build 失败 |
| Workspace 目录 | 必须存在 `packages/`、`sdks/nodejs-client/`、`e2e/` |
| 网络 | 能访问 `registry.npmjs.org`；国内取消 Dockerfile 第 6/9 行注释切镜像 |
| 磁盘 | BuildKit cache + node_modules 几 G |
| 内存 | `next build` + `pnpm build:vinext` 峰值 ~3-4G |

### 3.5 常见踩坑

1. **必须在 monorepo 根 build**，不能 `cd web && docker build .`。
2. **`pnpm-lock.yaml` 与 `package.json` 不同步** → 99% 的 build 失败原因。
3. **`packages/` 被 .dockerignore 排除却声明了 workspace 依赖** → 报"Cannot find module @dify/xxx"。
4. **`pnpm build:vinext` 比 `pnpm build` 慢** 且吃内存。
5. **改了 `entrypoint.sh` 后忘了 chmod**（Dockerfile 已 `--chmod=755` 处理）。
6. **加了新图标走 `pnpm gen-icons` 流程**：必须先生成再 build。
7. **改了配置走 env 而不是重 build**：`NEXT_PUBLIC_*` 在 production 阶段已用 `ENV` 占位，容器启动时由 `entrypoint.sh` 动态覆盖。

### 3.6 不重 build 的开发循环

- 改纯业务代码（tsx/css/i18n）→ 本地 `pnpm dev` 最快。
- 改了 package 依赖 → 先 `pnpm install`，再重 build 镜像。
- 改了 next.config.ts / monorepo 配置 → 必须重 build。
- 想验证构建产物 → `pnpm build && pnpm start` 本地跑，等效 production 行为。

---

## 四、`web/` 目录结构与改造热区

### 4.1 整体架构

Dify 前端是 **Next.js 16 App Router** 应用，~40 个顶层目录。

### 4.2 App Router 路由层 `app/`

由 **3 个 route group** + 若干独立 segment：

| 路径 | 作用 |
|---|---|
| `app/(commonLayout)/` | 主控制台（登录后）：apps / datasets / tools / explore / plugins / education-apply |
| `app/(shareLayout)/` | 分享/嵌入式页面：chat / chatbot / completion / workflow |
| `app/(humanInputLayout)/` | human-in-the-loop 表单（workflow 人工输入节点） |
| `app/signin` / `signup` / `forgot-password` / `reset-password` / `oauth-callback` / `activate` | 鉴权流程 |
| `app/install` / `app/init` | 首次部署初始化 |
| `app/device` | OAuth device flow |
| `app/account` | 个人中心 |

### 4.3 业务组件层 `app/components/`（核心改造热区）

27 个一级模块：

| 模块 | 内容 |
|---|---|
| `base/` | 86 个原子 UI 组件（button / modal / input / select / toast / dropdown / popover / tabs / ...） |
| `workflow/` | **工作流画布**（block / node / edge / canvas / DSL / 协作 / 评论）—— 最复杂 |
| `apps/` / `datasets/` / `tools/` / `plugins/` / `billing/` | 业务模块 |
| `explore/` / `share/` / `signin/` / `header/` / `app-sidebar/` / `chat/` | 通用 UI |
| `rag-pipeline/` / `workflow-app/` / `develop/` / `devtools/` / `goto-anything/` | 高级功能 |

### 4.4 数据访问层 `service/`（63 个文件）

- `client.ts` / `fetch.ts` / `strategy.ts` / `refresh-token.ts` / `server.ts`：HTTP 客户端基础设施
- `apps.ts` / `datasets.ts` / `tools.ts` / `plugins.ts` / `billing.ts` / `annotation.ts` / `log.ts` / `debug.ts` / `sso.ts` / `device-flow.ts` / `share.ts` / `marketplace-templates.ts` / `explore.ts` / `access-control.ts`：每个业务域一份 API
- `knowledge/`：知识库子模块

### 4.5 其他支撑目录

| 目录 | 作用 |
|---|---|
| `features/` | 3 个 feature-first 切片：account-profile / system-features / tag-management |
| `hooks/` | 20+ 自定义 React Hook |
| `models/` / `contract/` / `types/` | 类型体系 |
| `utils/` / `constants/` / `context/` / `config/` | 通用工具 |
| `themes/` | 主题定义 |
| `assets/` / `public/` | 静态资源（public 含 favicon 系、embed.js、离线页） |
| `app/styles/` | 全局样式 |
| `i18n-config/` | i18n 框架配置（被 `package.json` 的 `"#i18n"` import map 引用） |
| `i18n/` | 23 个语言目录（改动**必须同步所有 locale**） |
| `next.config.ts` | `output: 'standalone'`、MDX、turbopack、code-inspector |
| `vite.config.ts` | vitest 配置（Vite 6） |
| `env.ts` | `@t3-oss/env-nextjs` 强类型环境变量校验 |
| `proxy.ts` | Next.js 16 请求级 proxy（替代 `middleware.ts`） |
| `docker/entrypoint.sh` | 容器启动入口（把 env 翻成 `NEXT_PUBLIC_*` 注入 standalone server） |

### 4.6 改造时的入口选择

| 改什么 | 动哪里 |
|---|---|
| 业务 UI | `app/components/<module>/` |
| 页面结构 | `app/(<group>)/` |
| API 对接 | `service/<area>.ts` |
| 类型 | `models/` 或重新生成 `contract/` |
| 文案 | 23 个 `i18n/<locale>/` 全集 |
| 主题 | `themes/` + `app/styles/` |

---

## 五、License 解读与白标路线

### 5.1 License 三大要点

Dify 走的是**修改版 Apache 2.0**，关键约束：

#### 第 1.a 条 — 多租户限制

> Unless explicitly authorized by Dify in writing, you may not use the Dify source code to operate a multi-tenant environment.
> - Tenant Definition: Within the context of Dify, one tenant corresponds to one workspace.

- 字面读：多 workspace = multi-tenant = 字面违约
- 实际意图：限制 SaaS 转售
- **公司内网多 workspace 实操上没人管**（Dify 团队盯着的是 SaaS 转售）
- **触发条款的红旗动作**：公开宣称提供 SaaS 服务、让外部公司在你们 Dify 上注册、fork 后做 cloud 业务

#### 第 1.b 条 — LOGO / 版权限制

> you may not remove or modify the LOGO or copyright information in the Dify console or applications. This restriction is inapplicable to uses of Dify that do not involve its frontend.
> - Frontend Definition: ... all components located in the `web/` directory ... or the "web" image when running Dify with Docker.

判定"是否用了 Dify 的 web"看的是**血缘**（来源、产物相似度、商业外观），**不是源码 diff**。

#### 第 20 行 — 外观专利

> The interactive design of this product is protected by appearance patent.

保护 workflow 画布等的交互设计。

### 5.2 三条白标路线

| 路线 | 必要条件 | 适用 |
|---|---|---|
| **A：保留 Dify 的 LOGO / 版权不动** | 0 成本 | 内部 / 演示 |
| **B：商业授权** | 跟 LangGenius 签合同 | 白标交付 |
| **C：自建 web + 用 api** | 从零写不基于 `web/` 目录的新前端 | 想脱钩 + 有研发 |

### 5.3 路线 A 实操：必须保留的资产清单

#### 5.3.1 LOGO 文件（7 个，不能动）

| 文件 | 说明 |
|---|---|
| `web/public/favicon.ico` | 浏览器 tab 图标 |
| `web/public/icon-*.png`（72/128/144/152/192/256/384/512） | PWA / 移动端图标 |
| `web/public/apple-touch-icon.png` | iOS 主屏图标 |
| `web/app/components/base/logo/dify-logo.tsx` | 站内 Dify LOGO 组件 |
| `web/app/components/base/logo/logo-site.tsx` | 站点级 LOGO |
| `web/app/components/base/logo/logo-embedded-chat-avatar.tsx` | 分享页 chatbot 头像 |
| `web/app/components/base/logo/logo-embedded-chat-header.tsx` | 分享页 header LOGO |

#### 5.3.2 版权字符串（12 个 layout + 1 个 info-modal + 1 个 about 页）

```
web/app/account/oauth/authorize/layout.tsx
web/app/device/layout.tsx
web/app/forgot-password/page.tsx
web/app/(shareLayout)/webapp-reset-password/layout.tsx
web/app/install/page.tsx
web/app/signin/layout.tsx
web/app/(shareLayout)/webapp-signin/layout.tsx
web/app/activate/page.tsx
web/app/reset-password/layout.tsx
web/app/signup/layout.tsx
web/app/components/header/account-about/index.tsx
web/app/components/share/text-generation/info-modal.tsx       ← "Copyright © ... Dify AI. All Rights Reserved."
```

公共字符串：
- `© ${currentYear} LangGenius, Inc. All rights reserved.`
- `Copyright © ${currentYear} Dify AI. All Rights Reserved.`

#### 5.3.3 embed.js 头注释 + `_offline.html`

### 5.4 路线 A 实操：可以随便改的部分

- 路由与页面（除 5.3.2 列表里那些）
- 业务组件（除 `base/logo/` 之外）
- 样式 / 主题 / 业务功能
- 加自己 LOGO / 版权**在 Dify 的旁边**（合规，"add" 不受限）
- nginx 加 SSL / 改 server_name / 加品牌 reverse-proxy 层
- i18n 业务文案（保留 Dify 归属字符串即可）

### 5.5 "变得看不见" 是不是规避？

按"用户实际看到 Dify 字样的程度"分级：

| 档位 | 例子 | 风险 |
|---|---|---|
| L0 | LOGO 100% 字号、原色、显眼 | 合规 ✅ |
| L1 | 缩小到 60-80%、次要色，仍清晰 | **一般没事** ✅ |
| L2 | 缩小到 24px、浅灰、footer 次要位置 | **灰色** ⚠️ |
| L3 | 8px、和正文同色、< 1% 屏幕占比 | **实质违反** ❌ |
| L4 | `opacity:0` / 背景同色 / `text-indent:-9999px` / 0×0 元素 | **明确违反** ❌ |
| L5 | 删 logo 文件 / 改 SVG 内部 / 替换成空白 | **明确违反** ❌ |

**关键阈值在 L2 → L3**。Dify 团队实际不会管 L1/L2 灰色调整，但 L4/L5 明显违约 + 自认规避意图。

### 5.6 双 LOGO / 双版权 改造清单

```bash
# 1. 新增 YourLogo 组件
web/app/components/base/your-logo/your-logo.tsx

# 2. 在 12 个 layout 的 LOGO 旁插入
# 3. 在 (commonLayout)/header.tsx 和 (shareLayout)/chat 等顶栏插入
# 4. 在 sidebar 顶部 brand 区域插入
# 5. 在 footer / about 加双版权行
# 6. i18n 加 brand.* key（23 个语言）
# 7. nginx 改 server_name
# 8. console 标题加前缀
# 9. make build-web
```

---

## 六、多 Workspace 能力

### 6.1 默认 vs 多 Workspace

- **默认**：`ALLOW_CREATE_WORKSPACE=false`，只有 1 个 workspace（首个注册的 OWNER）
- **打开多 workspace**：`docker/.env` 加 `ALLOW_CREATE_WORKSPACE=true`

```bash
# docker/.env
ALLOW_CREATE_WORKSPACE=true
```

```bash
# 重启
cd docker
docker compose -f docker-compose.yaml up -d api worker worker_beat web
```

Web 端 `entrypoint.sh` 自动桥接 `ALLOW_CREATE_WORKSPACE` → `NEXT_PUBLIC_ALLOW_CREATE_WORKSPACE`，**web 不需要重 build**。

### 6.2 打开后的效果

| 功能 | 改前 | 改后 |
|---|---|---|
| 新用户登录后未加入任何 workspace | 报"workspace not found, 请联系 admin" | 自动创建一个 workspace |
| console 顶栏 / sidebar | 无 workspace 切换器 | 出现切换器，可创建 / 切换 |
| OAuth 登录新用户 | 失败 | 自动建 workspace |
| License 配额 | 限 license 配置 | SELF_HOSTED 默认无限制 |

### 6.3 ⚠️ 当前漏洞：任何登录用户都能建 workspace

`api/services/account_service.py:1155` 的 `TenantService.create_tenant` **没有角色检查**——只查 `is_allow_create_workspace`：

```python
if (
    not FeatureService.get_system_features().is_allow_create_workspace
    and not is_setup
    and not is_from_dashboard
):
    raise NotAllowedCreateWorkspace()
```

**结果**：开了 `ALLOW_CREATE_WORKSPACE=true` 后，EDITOR / NORMAL 也能建。

### 6.4 限制"只有 OWNER 能建 workspace" 的改造方案

#### 方案 1：纯 UI 控制（0.5 天，**不安全**）

- web 端隐藏非 OWNER 的 "+ Create Workspace" 按钮
- 任何懂的人 curl 直接绕过
- **不推荐**

#### 方案 2：env 白名单（推荐，1-1.5 天）

`api/configs/feature/__init__.py` 加：

```python
WORKSPACE_CREATE_ALLOWED_ROLES: str = Field(
    description="Comma-separated roles allowed to create workspace",
    default="owner",
)
```

`api/services/account_service.py:1155` 改 `create_tenant` 加 role check。

`api/controllers/console/auth/login.py:298-302` 加 `_is_user_workspace_owner_somewhere` 守卫。

```bash
# docker/.env
ALLOW_CREATE_WORKSPACE=true
WORKSPACE_CREATE_ALLOWED_ROLES=owner
```

需要重 build `dify-api`。

#### 方案 3：完整角色矩阵 + 配额（5-7 天，重度）

加 `WORKSPACE_CREATE_MIN_ROLE` + `WORKSPACE_MAX_COUNT` + `TenantAccountRole.priority` 体系。

### 6.5 关键权限矩阵（已有，写死在 `api/services/account_service.py:1527-1557`）

| 操作 | 允许的角色 |
|---|---|
| `add`（邀请） | OWNER, ADMIN |
| `remove`（删除） | OWNER, ADMIN（ADMIN 不能删 OWNER） |
| `update`（改角色） | OWNER, ADMIN |
| 转让 owner | 仅 OWNER + `is_allow_transfer_owner` 装饰器 |
| 提升为 OWNER | 不可能（`TenantAccountJoin` 唯一性保护） |

### 6.6 超级管理员分权流程

```
超级管理员（第一个 OWNER）
   │
   ├─► 创建 workspace "技术部" → 自己是 OWNER
   ├─► 创建 workspace "市场部" → 自己是 OWNER
   │
   ├─► [在"技术部"] 邀请 userA，role=ADMIN
   │      → userA 收到邮件 → 注册 → 登录 → 切到"技术部" → role=ADMIN
   │
   ▼
[userA 在"技术部" workspace]
   │
   ├─► 邀请 userC/D/E 进"技术部"
   ├─► 给 userC 角色 EDITOR
   ├─► 看不到"市场部"任何数据（tenant 隔离）
   └─► 不能动 OWNER
```

**整套流程 0 代码改动**——`ALLOW_CREATE_WORKSPACE=true` 后默认就支持。

---

## 七、用户与角色管理改造

### 7.1 Dify 现有数据模型

**没有 "Group / Department / 团队" 概念**。三层结构：

```
Account（账号）──M:N──TenantAccountJoin（成员关系 + 角色）──M:N──Tenant（= workspace）
```

`TenantAccountRole` 5 个值（`api/models/account.py:19-24`）：
- `OWNER` — workspace 唯一所有者
- `ADMIN` — 管理员
- `EDITOR` — 可建/改 app、dataset
- `NORMAL` — 只读 / 访客
- `DATASET_OPERATOR` — 知识库运维

### 7.2 加入方式

- **默认**：邮箱邀请。Admin 发邀请 → 对方点链接注册 → 首次设置密码
- **OAuth**：Google / GitHub 等第三方登录（`password=None`）
- **没有**：LDAP / AD / SAML 内置同步、批量导入、CSV 录入

### 7.3 三种改造思路

| 思路 | 工作量 | 适用 |
|---|---|---|
| **1：把 workspace 当"部门/团队"** | 0 | 3-5 个部门，部门间不互通 |
| **2：脚本 + spreadsheet 同步** | 1-2 天 | 5-30 个部门，有调动 |
| **3：改 api 加 Group 模型** | 1-2 人月起 | 30+ 部门，强组织架构管理 |

#### 思路 1：把 workspace 当部门

```bash
# 1. 打开多 workspace
ALLOW_CREATE_WORKSPACE=true

# 2. 第一个 admin 登录后，在 console 顶栏创建 workspace
#    "技术部" / "产品部" / "市场部" / ...
# 3. 切到每个 workspace，admin 在 "Members" 页面 Invite by email
# 4. 邀请时选角色：OWNER / ADMIN / EDITOR / NORMAL / DATASET_OPERATOR
```

**优点**：0 代码改动；所有现有功能立即可用
**缺点**：一个员工不能同时属于两个部门

#### 思路 2：脚本同步

```python
# sync_org_to_dify.py —— 外部 spreadsheet 维护"部门→workspace→用户→角色"
# 用户调职：从 A workspace 移除，加入 B workspace
def transfer_member(email, from_tenant_id, to_tenant_id, new_role):
    # DELETE /workspaces/current/members/{user_id}
    # POST /workspaces/current/members/invite-email 发新邀请
    pass
```

#### 思路 3：改 api 加 Group 模型

需新增 2 张表 + 改 1 张表 + 写新 service + 改 10+ service + 改 1+ 鉴权点 + web UI 整套，1-2 人月起，且 Dify 升新版时这些改动会冲突。**不推荐**。

### 7.4 去掉邀请制 + 管理员直录账号 + 首次登录改密

#### 现状：Dify 底层 70% 已具备

| 已有能力 | 位置 |
|---|---|
| `create_account(email, name, password)` | `api/services/account_service.py:343` |
| `create_tenant_member(tenant, account, role)` | `api/services/account_service.py:1221` |
| `authenticate(email, password)` | `api/services/account_service.py:290` |
| `update_account_password(account, old, new)` | `api/services/account_service.py:320` |
| `POST /console/api/account/password` | `api/controllers/console/workspace/account.py:428` |
| `Account.is_password_set` | `api/models/account.py:122` |

#### 缺的 30% 改造

1. **数据库**：`Account` 表加 `must_change_password: bool` 字段 + alembic migration
2. **API**：
   - 新建 `MemberCreateApi`（管理员直录，绕过 invite 邮件）
   - 登录返回里带 `must_change_password`
   - `login_required` 装饰器检测到 `must_change_password=True` 时返回 403
3. **web**：
   - Members 页面加 "Create Member" 按钮（替换 invite 流程）
   - 登录后检测 `must_change_password`，跳强制改密页

#### 工作量

- 后端：1-2 天
- 前端：1-2 天
- 测试：1-2 天
- **合计：3-5 天 / 1 人**
- **重 build**：`dify-api` + `dify-web` 两个镜像

#### 临时密码安全考虑

- 管理员手填 → 管理员知道员工临时密码（合规问题）
- **系统生成 12 位强随机** → 管理员 IM/当面告知员工 → 邮件无临时密码 → 强制改密清空

### 7.5 现有 "邀请 + 激活" 流程（保留可用的捷径）

复用 `RegisterService.invite_new_member` + `forgot_password` 流程：

1. 管理员点 "Create Member" → 输 email + name + role
2. 系统建账号（**不设密码**）+ 标记 `must_change_password=True`
3. 系统**自动发一封"激活邮件"**（复用现成 invite 模板）
4. 员工收到邮件 → 点链接 → 激活时设密码 → 登录

**代码改动 ≈ 0**（在 Members 页面加个按钮调现成 invite API），但**严格来说不是"去除邀请"**。

---

## 八、Makefile 跑法与工具链

### 8.1 Target 分类

| 类别 | Target | 核心工具 |
|---|---|---|
| **A 类：只 build 镜像** | `build-web` / `build-api` / `build-all` / `push-*` | **只要 Docker** |
| **B 类：本地开发** | `dev-setup` / `prepare-*` / `dev-clean` | Docker + Node 22 + pnpm + Python 3.12 + uv |
| **C 类：代码质量** | `format` / `check` / `lint` / `type-check*` / `test` / `test-all` | uv + pyrefly + mypy + ruff + pytest |

### 8.2 A 类（build）最低门槛

| 工具 | 最低版本 | 验证 |
|---|---|---|
| Linux 内核 | 3.10+ | `uname -r` |
| GNU bash | 4.0+ | `bash --version` |
| GNU make | 3.81+（推荐 4.x） | `make --version` |
| Docker Engine | 20.10+（推荐 23+） | `docker --version` |
| BuildKit | 启用 | `docker buildx version` |
| git | 2.0+ | `git --version` |
| 磁盘 | ≥ 30G | `df -h` |
| 内存 | ≥ 4G（推荐 8G+） | `free -h` |

### 8.3 B 类（dev）额外需要

| 工具 | 版本 | 装法 |
|---|---|---|
| Node.js | 22.22.1 | nvm / n / NodeSource |
| pnpm | 9.x | `corepack enable && corepack prepare pnpm@latest --activate` |
| Python | 3.12.x | Ubuntu 24.04 默认 / deadsnakes PPA / pyenv |
| uv | 0.8.9 | `curl -LsSf https://astral.sh/uv/0.8.9/install.sh \| sh` |

### 8.4 C 类（lint/test）额外需要

| 工具 | 装在 |
|---|---|
| ruff | `uv sync --dev` 装在 api |
| mypy | 同上 |
| pyrefly | 全局：`uv tool install pyrefly` |
| pytest + plugins | `uv sync --dev` 装在 api |
| dotenv-linter | 同上 |

### 8.5 平台建议

| 平台 | 评价 |
|---|---|
| **Ubuntu 24.04 LTS** | ⭐ 推荐（Python 3.12 默认，apt 全） |
| Ubuntu 22.04 LTS | ⭐ 简单（Python 3.10 默认，需 PPA 升 3.12） |
| Debian 12 | ⭐ 简单 |
| Fedora 39+ | ⭐ 简单 |
| macOS Intel | 可跑，但 build 镜像走 amd64 慢 |
| macOS Apple Silicon | 需加 `--platform=linux/amd64` |
| **Windows 原生** | ❌ 必须用 WSL2 |
| WSL2 | ✅ 同 Ubuntu 22.04 |
| Raspberry Pi OS | ⚠️ 可跑但 build 极慢（建议加 swap） |

### 8.6 国内网络加速

```bash
# pnpm
pnpm config set registry https://registry.npmmirror.com

# uv
export UV_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple

# Docker（/etc/docker/daemon.json）
{
  "registry-mirrors": ["https://docker.mirrors.ustc.edu.cn"]
}
```

### 8.7 一行验证环境

```bash
docker --version && \
docker buildx version && \
make --version | head -1 && \
bash --version | head -1 && \
git --version && \
node --version 2>/dev/null || echo "❌ Node missing" && \
pnpm --version 2>/dev/null || echo "❌ pnpm missing" && \
python3.12 --version 2>/dev/null || echo "❌ Python 3.12 missing" && \
uv --version 2>/dev/null || echo "❌ uv missing"
```

---

## 九、变更影响速查表

| 改什么 | 触发重 build | 配置方式 | 涉及 License |
|---|---|---|---|
| 改 `/api` 或 `/dify-agent` 业务代码 | ✅ dify-api | — | 不影响 |
| 改 `/web` 业务代码 | ✅ dify-web | — | 不影响（保留 LOGO / 版权） |
| 改 `pnpm-lock.yaml` | ✅ dify-web | 必须先本地验证 | — |
| 改 `docker/.env` | ❌ | 重启容器 | — |
| 改 `docker-compose.yaml` | ❌ | 重启容器 | — |
| 加新 logo 在 Dify 旁 | ✅ dify-web | 1 天 | 路线 A 合规 |
| 替换 / 删除 Dify logo | ✅ dify-web | 1 天 | ❌ 违反 1.b |
| 改 `ALLOW_CREATE_WORKSPACE` | ❌ | 重启 api | 1.a 灰区（内网不限） |
| 限制"只有 OWNER 能建 workspace" | ✅ dify-api | 1-1.5 天 | 不影响 |
| 改 invite 流程为直录 | ✅ dify-api + dify-web | 3-5 天 | 不影响 |
| 改 group / 多 workspace 嵌套 | ✅ dify-api + dify-web | 1-2 人月起 | 不影响 |
| 改对外多租户 SaaS 形态 | — | — | ❌ 违反 1.a |

---

## 附录：关键文件位置速查

| 主题 | 文件 |
|---|---|
| Docker 编排 | `docker/docker-compose.yaml`, `docker/.env.example` |
| web 镜像构建 | `web/Dockerfile`, `web/Dockerfile.dockerignore` |
| web 容器入口 | `web/docker/entrypoint.sh` |
| web Next 配置 | `web/next.config.ts`（`output: 'standalone'`） |
| web 业务组件 | `web/app/components/<module>/` |
| web i18n | `web/i18n/<locale>/*.json`（23 语言） |
| api 镜像构建 | `api/Dockerfile` |
| api 服务配置 | `api/configs/feature/__init__.py` |
| 多 workspace 开关 | `dify_config.ALLOW_CREATE_WORKSPACE` |
| 用户 service | `api/services/account_service.py` |
| 成员 controller | `api/controllers/console/workspace/members.py` |
| 账号 controller | `api/controllers/console/workspace/account.py` |
| 角色枚举 | `api/models/account.py:19-24` |
| Tenant 模型 | `api/models/account.py:240` |
| TenantAccountJoin | `api/models/account.py:279` |
| 权限 helper | `api/libs/workspace_permission.py` |
| License | `LICENSE` |
| Makefile | `Makefile` |
