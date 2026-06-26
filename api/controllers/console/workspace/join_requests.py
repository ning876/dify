"""LDAP 申请-审批工作台 API.

用户侧:
  GET    /workspaces/discoverable                  列出所有可申请 workspace + 自己的状态
  GET    /account/workspace-requests               我的申请 (?status=)
  POST   /account/workspace-requests               提交申请
  DELETE /account/workspace-requests/<id>          撤回 (PENDING -> CANCELLED)
  POST   /account/workspace-requests/<id>/resubmit 被拒后重新提

审批侧 (OWNER/ADMIN/超管):
  GET    /workspaces/current/join-requests         本 workspace 的申请 (?status=)
  POST   /workspaces/current/join-requests/<id>/approve
  POST   /workspaces/current/join-requests/<id>/reject
"""
from __future__ import annotations

from typing import Any, Literal

from flask import request
from flask_restx import Resource
from pydantic import BaseModel, Field, model_validator

from controllers.common.schema import register_schema_models
from controllers.console import console_ns
from controllers.console.workspace.error import (
    WorkspaceJoinRequestAlreadyMemberError,
    WorkspaceJoinRequestDuplicatePendingError,
    WorkspaceJoinRequestInvalidRoleError,
    WorkspaceJoinRequestInvalidStatusTransitionError,
    WorkspaceJoinRequestNotFoundError,
    WorkspaceJoinRequestPermissionDeniedError,
)
from controllers.console.wraps import (
    account_initialization_required,
    setup_required,
    with_current_user,
)
from libs.login import login_required
from models import Account
from services.workspace_join_service import (
    AlreadyMemberError,
    DuplicatePendingError,
    InvalidRoleError,
    InvalidStatusTransitionError,
    NotFoundError,
    PermissionDeniedError,
    REQUESTABLE_ROLES,
    WorkspaceJoinService,
)

# 状态字面量, 跟 models.workspace_join_request.WorkspaceJoinRequestStatus 同步
StatusLiteral = Literal["pending", "approved", "rejected", "cancelled"]


# ---- Pydantic 请求体 ----

class WorkspaceJoinRequestSubmitPayload(BaseModel):
    tenant_id: str = Field(..., description="目标 workspace id")
    role: Literal["normal", "editor"] = Field("normal", description="申请角色")
    note: str | None = Field(None, max_length=2000, description="申请理由")


class WorkspaceJoinRequestResubmitPayload(BaseModel):
    role: Literal["normal", "editor"] = Field("normal")
    note: str | None = Field(None, max_length=2000)

    @model_validator(mode="before")
    @classmethod
    def _strip_unknown(cls, data: Any) -> Any:
        # 防前端发 tenant_id 误传
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if k in {"role", "note"}}
        return data


class WorkspaceJoinRequestRejectPayload(BaseModel):
    reason: str = Field(..., min_length=1, max_length=2000, description="拒绝原因")


# 注册到 swagger
register_schema_models(console_ns, WorkspaceJoinRequestSubmitPayload,
                       WorkspaceJoinRequestResubmitPayload, WorkspaceJoinRequestRejectPayload)


# ---- 错误映射 ----

def _raise_from_service_error(e: Exception) -> None:
    """把 service 异常翻译成 HTTP 异常."""
    if isinstance(e, NotFoundError):
        raise WorkspaceJoinRequestNotFoundError()
    if isinstance(e, DuplicatePendingError):
        raise WorkspaceJoinRequestDuplicatePendingError()
    if isinstance(e, AlreadyMemberError):
        raise WorkspaceJoinRequestAlreadyMemberError()
    if isinstance(e, InvalidRoleError):
        raise WorkspaceJoinRequestInvalidRoleError()
    if isinstance(e, InvalidStatusTransitionError):
        raise WorkspaceJoinRequestInvalidStatusTransitionError()
    if isinstance(e, PermissionDeniedError):
        raise WorkspaceJoinRequestPermissionDeniedError()
    raise e


# ---- 用户侧端点 ----

@console_ns.route("/workspaces/discoverable")
class DiscoverableWorkspacesApi(Resource):
    @setup_required
    @login_required
    @account_initialization_required
    @with_current_user
    def get(self, current_user: Account):
        return {"workspaces": WorkspaceJoinService.list_joinable_workspaces(current_user)}


@console_ns.route("/account/workspace-requests")
class MyWorkspaceJoinRequestsApi(Resource):
    @setup_required
    @login_required
    @account_initialization_required
    @with_current_user
    def get(self, current_user: Account):
        status = request.args.get("status")
        if status and status not in {"pending", "approved", "rejected", "cancelled"}:
            raise WorkspaceJoinRequestInvalidStatusTransitionError()
        return {"requests": WorkspaceJoinService.list_my_requests(current_user, status=status)}

    @console_ns.expect(console_ns.models[WorkspaceJoinRequestSubmitPayload.__name__])
    @setup_required
    @login_required
    @account_initialization_required
    @with_current_user
    def post(self, current_user: Account):
        payload = console_ns.payload or {}
        args = WorkspaceJoinRequestSubmitPayload.model_validate(payload)
        try:
            req = WorkspaceJoinService.submit(
                current_user,
                tenant_id=args.tenant_id,
                role=args.role,
                note=args.note,
            )
        except (NotFoundError, DuplicatePendingError, AlreadyMemberError, InvalidRoleError) as e:
            _raise_from_service_error(e)
        return {"request": {
            "id": req.id,
            "tenant_id": req.tenant_id,
            "requested_role": req.requested_role,
            "status": req.status,
            "created_at": req.created_at.isoformat() if req.created_at else None,
        }}


@console_ns.route("/account/workspace-requests/<uuid:request_id>")
class MyWorkspaceJoinRequestItemApi(Resource):
    @setup_required
    @login_required
    @account_initialization_required
    @with_current_user
    def delete(self, current_user: Account, request_id: str):
        try:
            WorkspaceJoinService.cancel(current_user, str(request_id))
        except (NotFoundError, PermissionDeniedError, InvalidStatusTransitionError) as e:
            _raise_from_service_error(e)
        return {"result": "success"}


@console_ns.route("/account/workspace-requests/<uuid:request_id>/resubmit")
class MyWorkspaceJoinRequestResubmitApi(Resource):
    @console_ns.expect(console_ns.models[WorkspaceJoinRequestResubmitPayload.__name__])
    @setup_required
    @login_required
    @account_initialization_required
    @with_current_user
    def post(self, current_user: Account, request_id: str):
        payload = console_ns.payload or {}
        args = WorkspaceJoinRequestResubmitPayload.model_validate(payload)
        try:
            req = WorkspaceJoinService.resubmit(
                current_user,
                str(request_id),
                role=args.role,
                note=args.note,
            )
        except (NotFoundError, PermissionDeniedError, InvalidStatusTransitionError,
                DuplicatePendingError, AlreadyMemberError, InvalidRoleError) as e:
            _raise_from_service_error(e)
        return {"request": {
            "id": req.id,
            "tenant_id": req.tenant_id,
            "requested_role": req.requested_role,
            "status": req.status,
            "created_at": req.created_at.isoformat() if req.created_at else None,
        }}


# ---- 审批侧端点 (用 current workspace) ----

@console_ns.route("/workspaces/current/join-requests")
class WorkspaceJoinRequestsForCurrentApi(Resource):
    @setup_required
    @login_required
    @account_initialization_required
    @with_current_user
    def get(self, current_user: Account):
        from extensions.ext_database import db
        from models.account import TenantAccountJoin
        from sqlalchemy import select

        from services.account_service import TenantService

        # 拿 current tenant id (装饰器不直接提供, 自己查)
        # 不调用 with_current_tenant_id 因为它会 assert, 我们想给非成员一个"无审批权限"而不是 500
        current_join = db.session.scalar(
            select(TenantAccountJoin).where(
                TenantAccountJoin.account_id == current_user.id,
                TenantAccountJoin.current == True,  # noqa: E712
            )
        )
        if current_join is None:
            raise WorkspaceJoinRequestPermissionDeniedError()
        if not WorkspaceJoinService.can_review(current_join.tenant_id, current_user):
            raise WorkspaceJoinRequestPermissionDeniedError()

        status = request.args.get("status")
        if status and status not in {"pending", "approved", "rejected", "cancelled"}:
            raise WorkspaceJoinRequestInvalidStatusTransitionError()
        rows = WorkspaceJoinService.list_workspace_requests(current_join.tenant_id, status=status)
        return {"requests": rows}


@console_ns.route("/workspaces/current/join-requests/<uuid:request_id>/approve")
class WorkspaceJoinRequestApproveApi(Resource):
    @setup_required
    @login_required
    @account_initialization_required
    @with_current_user
    def post(self, current_user: Account, request_id: str):
        try:
            WorkspaceJoinService.approve(current_user, str(request_id))
        except (NotFoundError, PermissionDeniedError, InvalidStatusTransitionError) as e:
            _raise_from_service_error(e)
        return {"result": "success"}


@console_ns.route("/workspaces/current/join-requests/<uuid:request_id>/reject")
class WorkspaceJoinRequestRejectApi(Resource):
    @console_ns.expect(console_ns.models[WorkspaceJoinRequestRejectPayload.__name__])
    @setup_required
    @login_required
    @account_initialization_required
    @with_current_user
    def post(self, current_user: Account, request_id: str):
        payload = console_ns.payload or {}
        args = WorkspaceJoinRequestRejectPayload.model_validate(payload)
        try:
            WorkspaceJoinService.reject(current_user, str(request_id), reason=args.reason)
        except (NotFoundError, PermissionDeniedError, InvalidStatusTransitionError) as e:
            _raise_from_service_error(e)
        return {"result": "success"}
