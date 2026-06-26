"""LDAP 申请-审批工作流 service.

业务规则:
- 同一个 (account, tenant) 同一时间最多一条 PENDING.
- 申请人可撤 (PENDING -> CANCELLED), 可在被拒后重新提 (新建一行).
- 审批人 = 超管 OR 该 tenant 的 OWNER/ADMIN.
- approve(): 调用 TenantService.create_tenant_member (已存在则改 role, 不存在则建).
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import select

from configs import dify_config
from extensions.ext_database import db
from libs import ldap_auth as _ldap
from models.account import (
    Account,
    AccountIntegrate,
    Tenant,
    TenantAccountJoin,
    TenantAccountRole,
    TenantStatus,
)
from models.workspace_join_request import (
    WorkspaceJoinRequest,
    WorkspaceJoinRequestStatus,
)
from services.account_service import TenantService

logger = logging.getLogger(__name__)


# 公开可申请的角色
REQUESTABLE_ROLES = {TenantAccountRole.NORMAL.value, TenantAccountRole.EDITOR.value}


# -------- 异常 --------

class WorkspaceJoinRequestError(Exception):
    """业务错误基类."""


class DuplicatePendingError(WorkspaceJoinRequestError):
    """同 (account, tenant) 已存在 PENDING 申请."""


class AlreadyMemberError(WorkspaceJoinRequestError):
    """已经是该 workspace 成员 (无需申请)."""


class InvalidRoleError(WorkspaceJoinRequestError):
    """role 不在白名单 (NORMAL / EDITOR)."""


class NotFoundError(WorkspaceJoinRequestError):
    """申请不存在."""


class PermissionDeniedError(WorkspaceJoinRequestError):
    """审批人权限不足."""


class InvalidStatusTransitionError(WorkspaceJoinRequestError):
    """状态转换非法 (比如撤已批准的)."""


# -------- service --------

class WorkspaceJoinService:
    """所有 LDAP 申请-审批相关的业务逻辑集中地."""

    # ---- 1. 列表 ----

    @staticmethod
    def list_joinable_workspaces(account: Account) -> list[dict[str, Any]]:
        """返回所有 status=NORMAL 的 workspace, 每条附上该 account 的申请状态.

        status 取值: 'member' / 'pending' / 'rejected' / 'cancelled' / 'approved' / 'none'.
        """
        tenants = db.session.scalars(
            select(Tenant).where(Tenant.status == TenantStatus.NORMAL).order_by(Tenant.created_at.asc())
        ).all()

        # 一次拉所有相关 join + request 减少 round trip
        joined_tenant_ids: set[str] = set(
            db.session.scalars(
                select(TenantAccountJoin.tenant_id).where(TenantAccountJoin.account_id == account.id)
            ).all()
        )
        latest_request_per_tenant: dict[str, WorkspaceJoinRequest] = {}
        for r in db.session.scalars(
            select(WorkspaceJoinRequest)
            .where(WorkspaceJoinRequest.account_id == account.id)
            .order_by(WorkspaceJoinRequest.created_at.desc())
        ).all():
            latest_request_per_tenant.setdefault(r.tenant_id, r)

        out: list[dict[str, Any]] = []
        for t in tenants:
            req = latest_request_per_tenant.get(t.id)
            if t.id in joined_tenant_ids:
                status = "member"
            elif req is None:
                status = "none"
            elif req.status == WorkspaceJoinRequestStatus.PENDING.value:
                status = "pending"
            elif req.status == WorkspaceJoinRequestStatus.APPROVED.value:
                # 历史: 之前被批过但当前没 join (被踢了), 当作 none
                status = "none"
            elif req.status == WorkspaceJoinRequestStatus.REJECTED.value:
                status = "rejected"
            elif req.status == WorkspaceJoinRequestStatus.CANCELLED.value:
                status = "cancelled"
            else:
                status = "none"
            out.append({
                "id": t.id,
                "name": t.name,
                "created_at": t.created_at.isoformat() if t.created_at else None,
                "status": status,
                "request_id": req.id if req else None,
                "requested_role": req.requested_role if req else None,
                "reject_reason": req.reject_reason if req else None,
            })
        return out

    @staticmethod
    def list_my_requests(account: Account, status: str | None = None) -> list[dict[str, Any]]:
        """自己的所有申请, 按时间倒序."""
        stmt = select(WorkspaceJoinRequest).where(WorkspaceJoinRequest.account_id == account.id)
        if status:
            stmt = stmt.where(WorkspaceJoinRequest.status == status)
        stmt = stmt.order_by(WorkspaceJoinRequest.created_at.desc())
        rows = db.session.scalars(stmt).all()
        return [_serialize_request(r, include_tenant_name=True) for r in rows]

    @staticmethod
    def list_workspace_requests(tenant_id: str, status: str | None = None) -> list[dict[str, Any]]:
        """审批人用: 某 workspace 的所有申请."""
        stmt = select(WorkspaceJoinRequest).where(WorkspaceJoinRequest.tenant_id == tenant_id)
        if status:
            stmt = stmt.where(WorkspaceJoinRequest.status == status)
        stmt = stmt.order_by(WorkspaceJoinRequest.created_at.desc())
        rows = db.session.scalars(stmt).all()
        return [_serialize_request(r, include_account=True) for r in rows]

    # ---- 2. 提交 / 撤 / 重提 ----

    @staticmethod
    def submit(account: Account, tenant_id: str, role: str, note: str | None) -> WorkspaceJoinRequest:
        if role not in REQUESTABLE_ROLES:
            raise InvalidRoleError(f"role must be one of {sorted(REQUESTABLE_ROLES)}")

        tenant = db.session.get(Tenant, tenant_id)
        if tenant is None or tenant.status != TenantStatus.NORMAL:
            raise NotFoundError(f"workspace {tenant_id} not found or not joinable")

        # 已是 member 不需申请
        existing_join = db.session.scalar(
            select(TenantAccountJoin).where(
                TenantAccountJoin.tenant_id == tenant_id,
                TenantAccountJoin.account_id == account.id,
            )
        )
        if existing_join is not None:
            raise AlreadyMemberError("already a member of this workspace")

        # 同一 (account, tenant) 同一时间最多一条 PENDING
        pending = db.session.scalar(
            select(WorkspaceJoinRequest).where(
                WorkspaceJoinRequest.account_id == account.id,
                WorkspaceJoinRequest.tenant_id == tenant_id,
                WorkspaceJoinRequest.status == WorkspaceJoinRequestStatus.PENDING.value,
            )
        )
        if pending is not None:
            raise DuplicatePendingError("you already have a pending request for this workspace")

        req = WorkspaceJoinRequest(
            account_id=account.id,
            tenant_id=tenant_id,
            requested_role=role,
            status=WorkspaceJoinRequestStatus.PENDING.value,
            note=note,
        )
        db.session.add(req)
        db.session.commit()
        return req

    @staticmethod
    def cancel(account: Account, request_id: str) -> WorkspaceJoinRequest:
        req = db.session.get(WorkspaceJoinRequest, request_id)
        if req is None:
            raise NotFoundError("request not found")
        if req.account_id != account.id:
            raise PermissionDeniedError("not your request")
        if req.status != WorkspaceJoinRequestStatus.PENDING.value:
            raise InvalidStatusTransitionError(f"cannot cancel a {req.status} request")
        req.status = WorkspaceJoinRequestStatus.CANCELLED.value
        db.session.commit()
        return req

    @staticmethod
    def resubmit(account: Account, request_id: str, role: str, note: str | None) -> WorkspaceJoinRequest:
        """被拒后重新提: 新建一行, 历史保留 (audit 用)."""
        req = db.session.get(WorkspaceJoinRequest, request_id)
        if req is None:
            raise NotFoundError("request not found")
        if req.account_id != account.id:
            raise PermissionDeniedError("not your request")
        if req.status != WorkspaceJoinRequestStatus.REJECTED.value:
            raise InvalidStatusTransitionError("can only resubmit a rejected request")
        return WorkspaceJoinService.submit(account, req.tenant_id, role, note)

    # ---- 3. 审批 ----

    @staticmethod
    def approve(reviewer: Account, request_id: str) -> WorkspaceJoinRequest:
        req = db.session.get(WorkspaceJoinRequest, request_id)
        if req is None:
            raise NotFoundError("request not found")
        if not WorkspaceJoinService.can_review(req.tenant_id, reviewer):
            raise PermissionDeniedError("not allowed to review this request")
        if req.status != WorkspaceJoinRequestStatus.PENDING.value:
            raise InvalidStatusTransitionError(f"cannot approve a {req.status} request")

        tenant = db.session.get(Tenant, req.tenant_id)
        applicant = db.session.get(Account, req.account_id)
        if tenant is None or applicant is None:
            raise NotFoundError("tenant or applicant not found")

        # 已经有 join -> 仅改 role; 没有 -> 新建. OWNER 唯一性由 create_tenant_member 守护.
        # 对于本次场景 requested_role 是 NORMAL/EDITOR, 不会触发 OWNER 唯一性 raise.
        TenantService.create_tenant_member(tenant, applicant, role=req.requested_role)

        # 把新 join 设为 current (让用户下次登录能直接进)
        new_join = db.session.scalar(
            select(TenantAccountJoin).where(
                TenantAccountJoin.tenant_id == tenant.id,
                TenantAccountJoin.account_id == applicant.id,
            )
        )
        if new_join is not None and not new_join.current:
            # 把该用户其他 join 都置 current=False
            for j in db.session.scalars(
                select(TenantAccountJoin).where(TenantAccountJoin.account_id == applicant.id)
            ).all():
                j.current = (j.id == new_join.id)

        req.status = WorkspaceJoinRequestStatus.APPROVED.value
        req.reviewed_by = reviewer.id
        req.reviewed_at = datetime.utcnow()
        db.session.commit()
        return req

    @staticmethod
    def reject(reviewer: Account, request_id: str, reason: str) -> WorkspaceJoinRequest:
        req = db.session.get(WorkspaceJoinRequest, request_id)
        if req is None:
            raise NotFoundError("request not found")
        if not WorkspaceJoinService.can_review(req.tenant_id, reviewer):
            raise PermissionDeniedError("not allowed to review this request")
        if req.status != WorkspaceJoinRequestStatus.PENDING.value:
            raise InvalidStatusTransitionError(f"cannot reject a {req.status} request")
        req.status = WorkspaceJoinRequestStatus.REJECTED.value
        req.reviewed_by = reviewer.id
        req.reviewed_at = datetime.utcnow()
        req.reject_reason = reason or ""
        db.session.commit()
        return req

    # ---- 4. 权限 ----

    @staticmethod
    def can_review(tenant_id: str, reviewer: Account) -> bool:
        """超管 OR 该 tenant 的 OWNER/ADMIN."""
        if WorkspaceJoinService.is_super_admin(reviewer):
            return True
        role = TenantService.get_account_role_in_tenant(db.session, reviewer.id, tenant_id)
        return role in (TenantAccountRole.OWNER, TenantAccountRole.ADMIN)

    @staticmethod
    def is_super_admin(account: Account) -> bool:
        """LDAP 模式下: account 的 AccountIntegrate(open_id) 在 LDAP_SUPER_ADMIN_UPNS 白名单里.

        非 LDAP 模式: 没超管概念, 暂时返回 False (审批全靠 workspace OWNER/ADMIN).
        """
        if not dify_config.LDAP_ENABLED:
            return False
        # 1) 拿到 ldap open_id
        open_id = db.session.scalar(
            select(AccountIntegrate.open_id).where(
                AccountIntegrate.account_id == account.id,
                AccountIntegrate.provider == "ldap",
            )
        )
        if not open_id:
            return False
        # 2) 走 ldap_auth.is_super_admin 校验白名单
        return _ldap.is_super_admin(open_id)


# -------- 序列化 --------

def _serialize_request(req: WorkspaceJoinRequest, *, include_account: bool = False, include_tenant_name: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": req.id,
        "account_id": req.account_id,
        "tenant_id": req.tenant_id,
        "requested_role": req.requested_role,
        "status": req.status,
        "note": req.note,
        "reject_reason": req.reject_reason,
        "reviewed_by": req.reviewed_by,
        "reviewed_at": req.reviewed_at.isoformat() if req.reviewed_at else None,
        "created_at": req.created_at.isoformat() if req.created_at else None,
    }
    if include_account:
        acct = db.session.get(Account, req.account_id)
        out["account_email"] = acct.email if acct else None
        out["account_name"] = acct.name if acct else None
    if include_tenant_name:
        tenant = db.session.get(Tenant, req.tenant_id)
        out["tenant_name"] = tenant.name if tenant else None
    return out


__all__ = [
    "WorkspaceJoinService",
    "WorkspaceJoinRequestError",
    "DuplicatePendingError",
    "AlreadyMemberError",
    "InvalidRoleError",
    "NotFoundError",
    "PermissionDeniedError",
    "InvalidStatusTransitionError",
    "REQUESTABLE_ROLES",
]
