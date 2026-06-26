# Dify SIT 部署手册 (EVE Battery 私有化)

本文档描述如何把本仓库代码自动部署到 SIT 环境 (10.5.66.31), 含一次性配置和日常使用.

## 架构概览

```
开发机 git push origin dev
   │
   ▼
GitLab (10.1.3.232) 触发 .gitlab-ci.yml
   │
   ├── stage 1: build
   │     build:api / build:web 在 sit runner (10.5.66.31) 上
   │       docker build -f api/Dockerfile / web/Dockerfile
   │       docker push → harbor.evebattery.com/amtg/dify/{api,web}:<sha>
   │
   └── stage 2: deploy
         ssh 到 10.5.66.31 跑 deploy.sh
           - cd /opt/dify && git pull
           - docker compose pull api worker web
           - DIFY_IMAGE_TAG=<sha> docker compose up -d
           - flask db upgrade
```

第三方依赖镜像 (postgres / redis / nginx / weaviate / sandbox / plugin-daemon / minio ...) 全部从 `harbor.evebattery.com/docker-pull-public/...` 拉取, 不走外网.

---

## 一次性配置 (只需做一次)

### 1. SIT 服务器 (10.5.66.31) 上的准备工作

#### 1.1 docker login Harbor

```bash
# 在 10.5.66.31 上 (hello 用户):
docker login harbor.evebattery.com -u <harbor_user> -p <harbor_password>
# 凭证会写到 ~/.docker/config.json, 后续 CI runner 用这个 user 运行就免登
```

如果 GitLab runner 用独立 user (例如 gitlab-runner), 那要在 **runner 的 user** 下跑一次 docker login.

#### 1.2 确认 docker daemon 配置 (Harbor 是 HTTP, 需要加 insecure-registries)

```bash
# /etc/docker/daemon.json
{
  "insecure-registries": ["harbor.evebattery.com"]
}
# 然后 sudo systemctl restart docker
```

> Harbor 自签证书的话用 HTTP, 不需要 cert. 如果是正规 CA 证书, 可省.

#### 1.3 准备 /opt/dify 目录

```bash
sudo mkdir -p /opt/dify
sudo chown hello:hello /opt/dify
cd /opt/dify
git clone https://10.1.3.232/data-economy/ai/ai-lab-model/dify.git .
git checkout dev
```

> 如果 GitLab 用的是 SSH, 改成 `git@10.1.3.232:data-economy/ai/ai-lab-model/dify.git`.

#### 1.4 准备 .env

```bash
cd /opt/dify/docker
cp .env.example .env
# 编辑 .env, 至少改以下几项:
```

`.env` 必须改的项目 (SIT 必备):

| 变量 | 例子 | 备注 |
|---|---|---|
| `DB_PASSWORD` | 自生成强密码 | 数据库密码, 别用 difyai123456 |
| `REDIS_PASSWORD` | 自生成强密码 | 同上 |
| `SECRET_KEY` | `openssl rand -base64 42` | Dify 主密钥 |
| `CONSOLE_API_URL` | `http://10.5.66.31` | 浏览器访问地址 |
| `WEB_API_URL` / `APP_API_URL` | `http://10.5.66.31` | 同上 |
| `NEXT_PUBLIC_COOKIE_DOMAIN` | `10.5.66.31` | cookie 作用域 |
| `NGINX_SERVER_NAME` | `_` 或 `10.5.66.31` | nginx server_name |
| `LDAP_ENABLED` | `true` | |
| `LDAP_SERVER` | `ldap://<AD IP>:389` | 公司 AD 地址 |
| `LDAP_BIND_DN_TEMPLATE` | `{username}@EVE.Local` | UPN 模板 (Dify 业务侧**不存密码**) |
| `LDAP_SUPER_ADMIN_UPNS` | `136719@EVE.Local` | 超管 UPN 列表, 逗号分隔 |
| `LDAP_USER_SEARCH_BASE` | `OU=...,DC=eve,DC=local` | AD 用户 OU |

完整 LDAP 变量说明参见 [`docker/.env.example`](../docker/.env.example) 中的 `LDAP_*` 区块.

#### 1.5 docker compose 烟囱测试 (一次性, 验证基础设施)

在 pipeline 还没跑通前, 先手工 build 一个最小镜像验证 daemon / 网络 / Harbor 拉取都没问题:

```bash
cd /opt/dify
docker compose -f docker/docker-compose.yaml pull postgres redis nginx
# 应该能看到从 harbor.evebattery.com/docker-pull-public/... 拉镜像
```

如果这里卡住, 说明 docker daemon 没配好 / harbor.evebattery.com 网络不通, 先解决这些再走 pipeline.

### 2. GitLab group variables

在 GitLab `data-economy/ai/ai-lab-model` 组 → Settings → CI/CD → Variables, 确认/新建:

| 变量名 | 类型 | 说明 |
|---|---|---|
| `HARBOR_USER` | masked + protected | Harbor 账号 (docker login 用) |
| `HARBOR_PASSWORD` | masked + protected | Harbor 密码 |
| `SIT_SSH_USER` | masked + protected | SIT 服务器 user, 沿用 `ai-lab-model` 组已配的 `hello` |
| `SIT_SSH_HOST` | masked + protected | SIT 服务器 IP, 沿用 `10.5.66.31` |
| `SIT_SSH_PASSWORD` | masked + protected | SIT 服务器密码 |

> 已有 `ai-lab-model` 组变量的项目应该已经继承, 不用重配. 确认下没被项目级覆盖.

### 3. 确认 GitLab Runner 配置

SIT runner (tag=`sit`, host=10.5.66.31) 必须满足:

```toml
# /etc/gitlab-runner/config.toml
[[runners]]
  [runners.docker]
    privileged = true
    volumes = ["/cache", "/var/run/docker.sock:/var/run/docker.sock"]
    helper_image = "harbor.evebattery.com/docker-pull-public/gitlab-runner-helper:x86_64-v19.0.1"
```

如果 runner config.toml 没配这些, 改完 `sudo gitlab-runner restart`.

---

## 日常使用

### 推代码触发部署

```bash
# 在本机 (开发机) 上:
git checkout dev
git add -A
git commit -m "feat: 加了 XX 功能"
git push origin dev
```

### 看 pipeline

- GitLab → 项目 → CI/CD → Pipelines, 看 build / deploy 是否绿.
- 失败时点进 job → 看 trace.

### 排查 deploy 失败

SSH 到 SIT 服务器手工跑:

```bash
ssh hello@10.5.66.31
cd /opt/dify
docker compose -f docker/docker-compose.yaml ps
docker compose -f docker/docker-compose.yaml logs --tail=200 api
```

### 手工部署 (绕过 CI)

如果 CI 临时挂掉, 可以手工触发:

```bash
ssh hello@10.5.66.31
cd /opt/dify
git pull origin dev
IMAGE_TAG=$(git rev-parse --short HEAD) bash deploy.sh
```

### 回滚

```bash
# 把 IMAGE_TAG 指回上一个稳定版本
ssh hello@10.5.66.31
cd /opt/dify
DIFY_IMAGE_TAG=<旧 sha> docker compose -f docker/docker-compose.yaml up -d api worker web
```

---

## 已部署的服务清单 (SIT)

- **API** (`api`): `harbor.evebattery.com/amtg/dify/api:${IMAGE_TAG}`, port 5001, 通过 nginx 暴露
- **Worker** (`worker`): Celery default 队列
- **Worker Beat** (`worker_beat`): Celery beat 调度
- **Web** (`web`): Next.js 前端, port 3000, 通过 nginx 暴露
- **Postgres 15**: 数据持久化, port 5432
- **Redis 6**: 缓存 + Celery broker, port 6379
- **Weaviate 1.27**: 向量数据库 (默认 vector store)
- **Sandbox**: 代码执行沙箱
- **Plugin Daemon**: 插件运行时
- **Nginx**: 反向代理 80/443 入口
- **SSRF Proxy (Squid)**: 外网访问代理

API key / 密码 / Secret 等敏感变量**不要写进 compose 文件**, 全部通过 `.env` 注入.

---

## 已知问题 / TODO

1. **没有 lint / test 阶段**: 依赖 Dify 自带 `.gitlab-ci.yml` 跑 PR 检查. 我们只接管 release 流水线. 后续可加 `stage: test` 跑 pytest / vitest.
2. **没有 PRD 流水线**: PRD1 (10.100.1.111) / PRD2 (10.100.1.250) 后续接入, 走 `eve-setup-cicd` skill 的 `v*.*.*` tag 触发模式.
3. **APIPark 网关注册**: 当前没注册到 APIPark, 内部 IT 同事直连 SIT IP 即可. 如果要走统一网关, 后续加 `register:gateway:sit` 阶段.
4. **没有自动清理旧镜像**: 每次构建都会留一个 tag, 长期会膨胀. 后续加 `cleanup:images` 周期任务, 只保留最近 N 个 SHA.

---

## 相关文件

- [`deploy.sh`](../deploy.sh) — SIT 部署脚本
- [`.gitlab-ci.yml`](../.gitlab-ci.yml) — CI 流水线定义
- [`docker/docker-compose.yaml`](../docker/docker-compose.yaml) — 已替换 image 字段到 Harbor
- [`api/LDAP_INTEGRATION.md`](../api/LDAP_INTEGRATION.md) — LDAP 接入文档