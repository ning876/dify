"""Workspace 加入申请 (LDAP 场景: 申请-审批工作流)."""
from __future__ import annotations

import enum
import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from .base import TypeBase
from .types import EnumText, LongText, StringUUID


class WorkspaceJoinRequestStatus(enum.StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class WorkspaceJoinRequest(TypeBase):
    """LDAP 用户申请加入某 workspace.

    同一 (account_id, tenant_id) 同一时间最多一条 PENDING -- 在 service 层校验.
    requested_role 存 TenantAccountRole 字符串值, 这里不直接绑 enum 避免循环 import.
    """

    __tablename__ = "workspace_join_requests"
    __table_args__ = (
        sa.PrimaryKeyConstraint("id", name="workspace_join_request_pkey"),
        sa.Index("workspace_join_request_account_idx", "account_id"),
        sa.Index("workspace_join_request_tenant_idx", "tenant_id"),
        sa.Index("workspace_join_request_status_idx", "status"),
        sa.Index("workspace_join_request_tenant_status_idx", "tenant_id", "status"),
    )

    id: Mapped[str] = mapped_column(
        StringUUID,
        insert_default=lambda: str(uuid.uuid4()),
        default_factory=lambda: str(uuid.uuid4()),
        init=False,
    )
    account_id: Mapped[str] = mapped_column(StringUUID)
    tenant_id: Mapped[str] = mapped_column(StringUUID)
    # 取值见 models.account.TenantAccountRole: 'owner' / 'admin' / 'editor' / 'normal' / 'dataset_operator'
    requested_role: Mapped[str] = mapped_column(String(16), default="normal")
    status: Mapped[str] = mapped_column(
        EnumText(WorkspaceJoinRequestStatus, length=16),
        server_default=sa.text("'pending'"),
        default=WorkspaceJoinRequestStatus.PENDING,
    )
    note: Mapped[str | None] = mapped_column(LongText, default=None)
    reject_reason: Mapped[str | None] = mapped_column(LongText, default=None)
    reviewed_by: Mapped[str | None] = mapped_column(StringUUID, default=None)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.current_timestamp(), nullable=False, init=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.current_timestamp(),
        onupdate=func.current_timestamp(),
        nullable=False,
        init=False,
    )

