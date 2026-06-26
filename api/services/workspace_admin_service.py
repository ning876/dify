"""平台管理 - 工作台聚合统计.

服务对象: `LDAP_SUPER_ADMIN_UPNS` 列表里的账号 (通过 `WorkspaceJoinService.is_super_admin` 判定).
性能假设: 内部部署 workspace 数量 < 100, 单租户多 SQL 串行可接受. 量级上来后请加 Redis 缓存.
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from core.app.entities.app_invoke_entities import InvokeFrom
from extensions.ext_database import db
from libs.helper import to_timestamp
from models import Account, Tenant, TenantAccountJoin, TenantAccountRole
from models.enums import WorkflowRunTriggeredFrom
from models.model import App, AppMode, Message, OperationLog
from models.workflow import WorkflowRun


class WorkspaceAdminService:
    """聚合查询, 供 `/admin/workspaces` 系列端点使用."""

    # 默认 / 限制
    DEFAULT_DAYS = 7
    MIN_DAYS = 1
    MAX_DAYS = 90
    MAX_LIMIT = 100
    DEFAULT_LIMIT = 20

    @classmethod
    def list_workspaces(
        cls,
        *,
        page: int,
        limit: int,
        keyword: str | None = None,
        days: int = DEFAULT_DAYS,
    ) -> dict[str, Any]:
        """分页列出所有 tenant, 附 app_count / member_count / api_call_count (近 days 天)."""
        limit = max(1, min(limit, cls.MAX_LIMIT))
        page = max(1, page)
        days = max(cls.MIN_DAYS, min(days, cls.MAX_DAYS))
        since = datetime.now(UTC) - timedelta(days=days)

        # 1) tenant 列表 + 关键词过滤
        stmt = select(Tenant).order_by(Tenant.created_at.desc())
        count_stmt = select(func.count(Tenant.id))
        if keyword:
            like = f"%{keyword.strip()}%"
            stmt = stmt.where(Tenant.name.ilike(like))
            count_stmt = count_stmt.where(Tenant.name.ilike(like))
        total = db.session.scalar(count_stmt) or 0
        rows = db.session.scalars(
            stmt.offset((page - 1) * limit).limit(limit)
        ).all()

        items = [cls._build_workspace_row(t, since=since) for t in rows]
        return {
            "items": items,
            "total": total,
            "page": page,
            "limit": limit,
            "has_more": page * limit < total,
        }

    @classmethod
    def list_member_logins(
        cls,
        tenant_id: str,
        *,
        days: int = DEFAULT_DAYS,
    ) -> dict[str, Any]:
        """列出某 tenant 内所有成员 + 近 days 天登录次数."""
        days = max(cls.MIN_DAYS, min(days, cls.MAX_DAYS))
        since = datetime.now(UTC) - timedelta(days=days)

        tenant = db.session.get(Tenant, tenant_id)
        if tenant is None:
            return {"tenant": None, "accounts": []}

        # join Account + TenantAccountJoin
        rows = db.session.execute(
            select(Account, TenantAccountJoin.role, TenantAccountJoin.created_at)
            .join(TenantAccountJoin, TenantAccountJoin.account_id == Account.id)
            .where(TenantAccountJoin.tenant_id == tenant_id)
            .order_by(TenantAccountJoin.created_at.asc())
        ).all()

        # 登录次数 (group by account_id) - 一次 SQL 全部
        login_counts_stmt = (
            select(OperationLog.account_id, func.count(OperationLog.id))
            .where(
                OperationLog.tenant_id == tenant_id,
                OperationLog.action == "login",
                OperationLog.created_at >= since,
            )
            .group_by(OperationLog.account_id)
        )
        login_counts: dict[str, int] = {
            aid: cnt for aid, cnt in db.session.execute(login_counts_stmt).all()
        }

        # 兜底: OperationLog 没有记录时, 用 Account.last_login_at 兜底 (给个 bool=1 表示"近 N 天有登过")
        accounts_out: list[dict[str, Any]] = []
        for account, role, joined_at in rows:
            logins = login_counts.get(account.id, 0)
            if logins == 0 and account.last_login_at and account.last_login_at >= since:
                logins = 1
            accounts_out.append({
                "id": account.id,
                "name": account.name,
                "email": account.email,
                "avatar_url": account.avatar,
                "role": role.value if hasattr(role, "value") else str(role),
                "status": account.status.value if hasattr(account.status, "value") else str(account.status),
                "joined_at": to_timestamp(joined_at),
                "last_login_at": to_timestamp(account.last_login_at),
                "last_login_ip": account.last_login_ip,
                "logins_in_window": logins,
            })

        # 按登录次数降序, 让活跃用户置顶
        accounts_out.sort(key=lambda a: a["logins_in_window"], reverse=True)

        return {
            "tenant": {
                "id": tenant.id,
                "name": tenant.name,
                "plan": tenant.plan,
                "status": tenant.status,
                "created_at": to_timestamp(tenant.created_at),
            },
            "accounts": accounts_out,
        }

    # ---------- 内部: 单 tenant 聚合 ----------

    @classmethod
    def _build_workspace_row(cls, tenant: Tenant, *, since: datetime) -> dict[str, Any]:
        member_count = db.session.scalar(
            select(func.count(TenantAccountJoin.id)).where(TenantAccountJoin.tenant_id == tenant.id)
        ) or 0
        app_count = db.session.scalar(
            select(func.count(App.id)).where(
                App.tenant_id == tenant.id,
                App.is_universal.is_(False),
            )
        ) or 0
        api_call_count = cls._count_api_calls(tenant.id, since)

        owner = cls._find_owner(tenant.id)

        return {
            "id": tenant.id,
            "name": tenant.name,
            "plan": tenant.plan,
            "status": tenant.status,
            "created_at": to_timestamp(tenant.created_at),
            "owner": owner,
            "member_count": int(member_count),
            "app_count": int(app_count),
            "api_call_count": int(api_call_count),
        }

    @classmethod
    def _count_api_calls(cls, tenant_id: str, since: datetime) -> int:
        # messages: 关联 app.tenant_id
        msg_count = db.session.scalar(
            select(func.count(Message.id))
            .join(App, App.id == Message.app_id)
            .where(
                App.tenant_id == tenant_id,
                Message.invoke_from != InvokeFrom.DEBUGGER,
                Message.created_at >= since,
            )
        ) or 0
        # workflow runs: 直接有 tenant_id
        wf_count = db.session.scalar(
            select(func.count(WorkflowRun.id)).where(
                WorkflowRun.tenant_id == tenant_id,
                WorkflowRun.triggered_from.in_([
                    WorkflowRunTriggeredFrom.APP_RUN,
                    WorkflowRunTriggeredFrom.WEBHOOK,
                    WorkflowRunTriggeredFrom.SCHEDULE,
                    WorkflowRunTriggeredFrom.PLUGIN,
                ]),
                WorkflowRun.created_at >= since,
            )
        ) or 0
        return int(msg_count) + int(wf_count)

    @classmethod
    def _find_owner(cls, tenant_id: str) -> dict[str, Any] | None:
        # 先找 OWNER
        owner_join = db.session.execute(
            select(Account, TenantAccountJoin)
            .join(TenantAccountJoin, TenantAccountJoin.account_id == Account.id)
            .where(
                TenantAccountJoin.tenant_id == tenant_id,
                TenantAccountJoin.role == TenantAccountRole.OWNER,
            )
            .order_by(TenantAccountJoin.created_at.asc())
            .limit(1)
        ).first()
        if owner_join is not None:
            acct, join = owner_join
            return {
                "id": acct.id,
                "name": acct.name,
                "email": acct.email,
                "role": join.role.value if hasattr(join.role, "value") else str(join.role),
            }
        # 兜底: 最早一个 ADMIN
        admin_join = db.session.execute(
            select(Account, TenantAccountJoin)
            .join(TenantAccountJoin, TenantAccountJoin.account_id == Account.id)
            .where(
                TenantAccountJoin.tenant_id == tenant_id,
                TenantAccountJoin.role == TenantAccountRole.ADMIN,
            )
            .order_by(TenantAccountJoin.created_at.asc())
            .limit(1)
        ).first()
        if admin_join is not None:
            acct, join = admin_join
            return {
                "id": acct.id,
                "name": acct.name,
                "email": acct.email,
                "role": join.role.value if hasattr(join.role, "value") else str(join.role),
            }
        return None
