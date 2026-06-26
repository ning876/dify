# Dify × 公司 AD 接入说明

> 内部使用, 不涉及 Dify 商标 / Logo 改写, 走的是 LDAP 鉴权 + 后端账号改造.

## 一次性配置

`.env` (按 `.env.example` 末尾那段抄, 改值即可):

```bash
LDAP_ENABLED=false                    # 第一步先保持 false, 跑通自检再翻成 true
LDAP_SERVER=ldap://10.1.1.2:389
LDAP_DOMAIN=EVE.Local
LDAP_USER_SEARCH_BASE=                # 留空走全域; 提速建议填 OU=EVE Users 之类的搜索根
LDAP_BIND_DN=CN=dify-svc,OU=ServiceAccounts,DC=eve,DC=local
LDAP_BIND_PASSWORD=*****              # 服务账号密码, 用普通域账号即可, **不要给域管**
LDAP_USE_STARTTLS=false               # 389 + 内网: false 即可; 跨网段建议 true
LDAP_DEFAULT_ROLE=NORMAL              # 普通员工默认 NORMAL (查看权限)
LDAP_WORKSPACE_OU_INDEX=-1            # -1 = 用最深 OU 当 workspace 名 (团队/部门级)
LDAP_SUPER_ADMIN_UPNS=136719@EVE.Local
LDAP_SUPER_ADMIN_ROLE=OWNER
LDAP_SUPER_ADMIN_FALLBACK_ROLE=ADMIN  # 目标 workspace 已有 OWNER 时, 超管降级到的角色
LDAP_BYPASS_LOCAL_EMAILS=             # IT/迁移期账号白名单 (走原 Dify 密码登录)
```

## 上线 checklist

1. **AD 端**: 让 IT 在 `EVE Users / [公司] / [部门] / [子部门]` 路径下确认几个测试账号的 DN, 记下服务账号的 DN 和密码.
2. **服务账号**: 建一个只读账号 `dify-svc` (Domain Users 即可), 不要给 Domain Admin 权限.
3. **后端改 .env** (LDAP_ENABLED 暂留 false)
4. **重启 API + worker**:
   ```bash
   docker compose restart api worker beat
   ```
5. **自检** (用有 LDAP_BIND_DN 的 env 起一次性容器):
   ```bash
   docker compose exec api flask ldap-check
   docker compose exec api flask ldap-check --upn 136719@EVE.Local   # 试一次完整 bind
   ```
   - TCP 389/636 通
   - 服务账号 bind 成功
   - baseDN 解析正确
   - rootDSE vendorName = `Active Directory`
   - 抽样能查到 user
   - 模拟登录解析的 dn / email / name 都对
6. **打开开关**: 把 `.env` 里的 `LDAP_ENABLED` 改成 `true`, 再重启一次.
7. **冒烟登录**: 用 136719 走 `http://<dify>/signin` 输 UPN + 公司 AD 密码登录.
   - 期望: 直接进默认 workspace
   - 数据库里能看到 `accounts.password IS NULL` (Dify 没存密码)
   - `tenant_account_joins` 里有 136719 作为 OWNER (或 ADMIN, 看 LDAP_SUPER_ADMIN_FALLBACK_ROLE) 的 join 记录
8. **给同事用**: 让一个普通员工首次登录 — 现在改为**先登录 → 跳到 `/apply-workspace` → 选 workspace + 角色 → 提交申请 → 等审批**, 不再自动建/进 workspace. 见下方"申请-审批工作流".

## 行为约定

| 场景 | 行为 |
| --- | --- |
| LDAP_ENABLED=false | 一切走原 Dify 邮箱密码, 行为不变 |
| LDAP_ENABLED=true + 白名单账号 | 走原 Dify 邮箱密码 (给 IT 紧急用) |
| LDAP_ENABLED=true + 普通员工 | AD bind 一次, 密码丢弃, 建账号(状态 ACTIVE), **不挂任何 workspace**; 落地到 `/apply-workspace` 申请页 |
| LDAP_ENABLED=true + 超管 UPN | 上面之外, 额外被加为所有 workspace 的 OWNER(或 fallback 角色); 之后每 30 分钟兜底再补一次 |
| AD 不可达 | 后端 5s 超时, 前端提示 `authentication_failed`; AD 不会成为性能瓶颈 |
| 员工离职 / 改 OU | 改 AD 后, 下次登录即生效(被禁用账号无法登录); 已有的 workspace 成员由 OWNER 手动踢 |

## 申请-审批工作流 (Request-to-Join)

`LDAP_ENABLED=true` 时, **普通员工首次登录不会自动进 workspace**. 流程:

1. 员工 AD bind 成功 → 账号建好(ACTIVE) → 跳到 `/apply-workspace` 落地页
2. 落地页列出所有 NORMAL 状态的工作台, 每条标出该员工的状态:
   - `未申请` (none) — 申请按钮
   - `待审批` (pending) — 撤回按钮
   - `已通过` (approved) — 进入按钮(下次登录即用该 workspace)
   - `已拒绝` (rejected) — 重新申请按钮, 显示拒绝原因
   - `已加入` (member) — 进入按钮
3. 员工选一个 workspace, 选 `viewer(只读)` 或 `editor(可建应用)`, 写申请理由 → 提交
4. **谁能审批**:
   - 超管: 任何 workspace 的申请
   - 该 workspace 的 OWNER/ADMIN
5. 审批人进工作台成员管理页 → 顶部 "待我审批" 面板 → 批准 / 拒绝(带原因)
6. 批准后系统自动建 `tenant_account_joins` 行, 用户下次登录直接进该 workspace
7. 用户在 **账户设置 → 我的工作台申请** 也能看自己的历史, 撤回 / 重新提交

### 数据表

`workspace_join_requests` (新增) — 申请记录, 关键字段:

| 字段 | 说明 |
| --- | --- |
| account_id | 申请人 |
| tenant_id | 目标 workspace |
| requested_role | `normal` 或 `editor` |
| status | `pending` / `approved` / `rejected` / `cancelled` |
| note | 申请理由 |
| reject_reason | 拒绝原因 |
| reviewed_by / reviewed_at | 审批人 / 时间 |

唯一性: 同一 (account, tenant) 不允许同时存在两条 PENDING. 已拒绝的允许重新提交, 此时**新建一行**保留历史.

### 端点(均为已登录)

| 方法 | 路径 | 谁能调 | 用途 |
| --- | --- | --- | --- |
| GET | `/console/api/workspaces/discoverable` | 任意登录 | 列所有 workspace + 当前账号状态 |
| GET | `/console/api/account/workspace-requests` | 自己 | 自己的申请历史 (支持 `?status=`) |
| POST | `/console/api/account/workspace-requests` | 自己 | 提交申请 (body: tenant_id, role, note?) |
| DELETE | `/console/api/account/workspace-requests/<id>` | 自己 | 撤回 (PENDING → CANCELLED) |
| POST | `/console/api/account/workspace-requests/<id>/resubmit` | 自己 | 被拒后重新提交 |
| GET | `/console/api/workspaces/current/join-requests` | OWNER/ADMIN/超管 | 本 workspace 的申请 (支持 `?status=`) |
| POST | `/console/api/workspaces/current/join-requests/<id>/approve` | OWNER/ADMIN/超管 | 批准 |
| POST | `/console/api/workspaces/current/join-requests/<id>/reject` | OWNER/ADMIN/超管 | 拒绝 (body: reason) |

### 已知约束 / 不做

- **不再自动建 workspace**: 申请者只是申请加入已存在的 workspace; 新建 workspace 仍走 Dify 原生路径(超管手动 / `flask create-tenant`).
- **不开放 OWNER/ADMIN 申请**: 只能申请 NORMAL 或 EDITOR, 避免越权.
- **未做**: 邮件通知, 申请超时自动 EXPIRED, 审计日志, role 升降级. 留 v1.1.

## 已动的文件 (备查)

- `api/configs/feature/__init__.py` — `LdapConfig` 段 (含 `LDAP_SUPER_ADMIN_FALLBACK_ROLE`)
- `api/libs/ldap_auth.py` — 新增, AD 客户端封装
- `api/services/account_service.py` — `authenticate` 派发到 LDAP 路径, `load_user` 允许 0 tenants
- `api/services/feature_service.py` — 加 `ldap_enabled` / `ldap_domain` 字段
- `api/services/workspace_join_service.py` — **新增**, 申请/审批业务规则集中地
- `api/models/workspace_join_request.py` — **新增**, 申请表
- `api/migrations/versions/2026_06_12_xxxx-*_add_workspace_join_requests.py` — **新增** migration
- `api/controllers/console/workspace/join_requests.py` — **新增**, 8 个端点
- `api/controllers/console/auth/login.py` — 0 tenants LDAP 用户返回 `needs_workspace: true`
- `api/controllers/console/workspace/workspace.py` — `/workspaces/current` 无 tenant 时不 raise
- `api/extensions/ext_celery.py` — 挂 `ldap_super_admin_sync` 每 30 分钟跑
- `api/tasks/ldap_workspace_sync_task.py` — 新增, 超管兜底 (带 fallback 角色)
- `api/commands/ldap.py` — 新增, `flask ldap-check` 自检命令
- `api/controllers/console/wraps.py` — LDAP 模式下 403 关闭邮箱密码/注册
- `api/.env.example` — 末尾新增 LDAP 段 (含 `LDAP_SUPER_ADMIN_FALLBACK_ROLE`)
- `web/app/signin/components/mail-and-password-auth.tsx` — LDAP 占位符 + UPN 输入框; 登录后读 `needs_workspace` 跳落地页
- `web/app/apply-workspace/{layout,page}.tsx` — **新增**, 申请落地页(独立 layout, 不挂 AppContextProvider)
- `web/app/account/(commonLayout)/account-page/index.tsx` — 加"我的工作台申请"卡片 + 重提 dialog
- `web/app/components/header/account-setting/members-page/index.tsx` — 加"待我审批"面板 + 拒绝 dialog
- `web/context/app-context-provider.tsx` — LDAP 模式下无 tenant 时兜底 redirect
- `web/service/common.ts` — 8 个新端点 + 相关类型
- `web/i18n/en-US/login.json` — 加 `account` / `ldapHint` / `applyWorkspace` / `myRequests` 词条
- `packages/contracts/.../system-features/{types,zod}.gen.ts` — 加 `ldap_enabled` / `ldap_domain`

## 运维命令

```bash
# 1. AD 自检
flask ldap-check
flask ldap-check --upn 136719@EVE.Local     # 会提示输入密码, 不会落盘

# 2. 看 Celery beat 是否挂上了
docker compose exec worker celery -A app.celery inspect registered
# 应该能看到 ldap.sync.super_admin

# 3. 手动跑一次超管同步 (新建 workspace 后想立刻生效, 不必等 30 分钟)
docker compose exec api flask shell -c "from tasks.ldap_workspace_sync_task import sync_super_admin_into_all_workspaces; print(sync_super_admin_into_all_workspaces())"

# 4. 看是哪个 Dify 账号绑了哪个 AD UPN
psql -h <pg-host> -U postgres -d dify -c "SELECT a.email, ai.open_id, ai.provider FROM account_integrates ai JOIN accounts a ON a.id = ai.account_id WHERE ai.provider = 'ldap';"
```
