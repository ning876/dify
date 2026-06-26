"""平台管理 API - 工作台聚合统计 + 成员登录活动.

仅 `LDAP_SUPER_ADMIN_UPNS` 列表里的账号可访问. 复用 `WorkspaceJoinService.is_super_admin`.

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | /admin/workspaces?page=&limit=&keyword=&days= | 全量 workspace 列表 + 聚合统计 |
| GET | /admin/workspaces/<tenant_id>/member-logins?days= | 某 workspace 成员 + 登录信息 |
"""
from __future__ import annotations

from flask import request
from flask_restx import Resource
from pydantic import BaseModel, Field

from controllers.common.schema import register_schema_models
from controllers.console import console_ns
from controllers.console.workspace.error import WorkspaceJoinRequestPermissionDeniedError
from controllers.console.wraps import (
    account_initialization_required,
    enterprise_license_required,
    setup_required,
    with_current_user,
)
from libs.login import login_required
from models import Account
from services.workspace_admin_service import WorkspaceAdminService
from services.workspace_join_service import WorkspaceJoinService


# --- Schemas ---


class PlatformWorkspaceListQuery(BaseModel):
    page: int = Field(default=1, ge=1, le=99999)
    limit: int = Field(default=20, ge=1, le=WorkspaceAdminService.MAX_LIMIT)
    keyword: str | None = None
    days: int = Field(default=WorkspaceAdminService.DEFAULT_DAYS, ge=1, le=WorkspaceAdminService.MAX_DAYS)


class PlatformMemberLoginsQuery(BaseModel):
    days: int = Field(default=WorkspaceAdminService.DEFAULT_DAYS, ge=1, le=WorkspaceAdminService.MAX_DAYS)


class PlatformWorkspaceOwnerSchema(BaseModel):
    id: str
    name: str | None
    email: str
    role: str


class PlatformWorkspaceItemSchema(BaseModel):
    id: str
    name: str
    plan: str
    status: str
    created_at: int | None
    owner: PlatformWorkspaceOwnerSchema | None
    member_count: int
    app_count: int
    api_call_count: int


class PlatformWorkspaceListResponse(BaseModel):
    items: list[PlatformWorkspaceItemSchema]
    total: int
    page: int
    limit: int
    has_more: bool


class MemberLoginItemSchema(BaseModel):
    id: str
    name: str | None
    email: str
    avatar_url: str | None = None
    role: str
    status: str
    joined_at: int | None
    last_login_at: int | None
    last_login_ip: str | None
    logins_in_window: int


class MemberLoginTenantSchema(BaseModel):
    id: str
    name: str
    plan: str
    status: str
    created_at: int | None


class MemberLoginsResponse(BaseModel):
    tenant: MemberLoginTenantSchema | None
    accounts: list[MemberLoginItemSchema]


register_schema_models(
    console_ns,
    PlatformWorkspaceListQuery,
    PlatformMemberLoginsQuery,
    PlatformWorkspaceListResponse,
    MemberLoginsResponse,
)


# --- Helpers ---


def _require_platform_admin(current_user: Account) -> None:
    if not WorkspaceJoinService.is_super_admin(current_user):
        raise WorkspaceJoinRequestPermissionDeniedError()


# --- Endpoints ---


@console_ns.route("/admin/workspaces")
class PlatformWorkspacesApi(Resource):
    @setup_required
    @login_required
    @account_initialization_required
    @enterprise_license_required
    @console_ns.response(200, "Success", PlatformWorkspaceListResponse)
    @with_current_user
    def get(self, current_user: Account):
        _require_platform_admin(current_user)
        args = PlatformWorkspaceListQuery.model_validate(request.args.to_dict(flat=True))
        return WorkspaceAdminService.list_workspaces(
            page=args.page,
            limit=args.limit,
            keyword=args.keyword,
            days=args.days,
        )


@console_ns.route("/admin/workspaces/<uuid:tenant_id>/member-logins")
class PlatformMemberLoginsApi(Resource):
    @setup_required
    @login_required
    @account_initialization_required
    @enterprise_license_required
    @console_ns.response(200, "Success", MemberLoginsResponse)
    @with_current_user
    def get(self, current_user: Account, tenant_id: str):
        _require_platform_admin(current_user)
        args = PlatformMemberLoginsQuery.model_validate(request.args.to_dict(flat=True))
        return WorkspaceAdminService.list_member_logins(tenant_id, days=args.days)
