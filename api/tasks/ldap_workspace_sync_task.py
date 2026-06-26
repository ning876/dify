"""LDAP 周期性同步任务: 确保超级管理员被加入所有 workspace."""
from __future__ import annotations
import logging

from celery import shared_task
from sqlalchemy import select

from configs import dify_config
from extensions.ext_database import db
from libs import ldap_auth as _ldap
from libs.ldap_auth import LdapServerUnavailable
from models.account import (
    Account,
    AccountIntegrate,
    AccountStatus,
    Tenant,
    TenantAccountJoin,
    TenantStatus,
)
from services.account_service import TenantService

logger = logging.getLogger(__name__)


@shared_task(name="ldap.sync.super_admin", bind=True, max_retries=2, default_retry_delay=300)
def sync_super_admin_into_all_workspaces(self):
    """每 N 分钟跑一次, 把 LDAP_SUPER_ADMIN_UPNS 里配置的账号拉满所有 workspace OWNER 角色.

    启动 LDAP_AUTO_CREATE_USER=false 时, 超管账号不会被 login 路径创建, 这里要兜底建一下.
    """
    cfg = dify_config
    if not cfg.LDAP_ENABLED or not cfg.LDAP_SUPER_ADMIN_UPNS:
        return {"skipped": True, "reason": "ldap disabled or no super admin configured"}

    ups = [u.strip() for u in cfg.LDAP_SUPER_ADMIN_UPNS.split(",") if u.strip()]
    all_tenants = db.session.scalars(
        select(Tenant).where(Tenant.status == TenantStatus.NORMAL)
    ).all()
    if not all_tenants:
        return {"skipped": True, "reason": "no workspaces yet"}

    stats = {"super_admins": 0, "workspaces": len(all_tenants), "memberships_created": 0}
    for upn in ups:
        # 找/建账号
        account = _get_or_create_account_for_super_admin(upn)
        if account is None:
            logger.warning("LDAP sync: cannot resolve account for super admin %s", upn)
            continue
        stats["super_admins"] += 1
        for tenant in all_tenants:
            joined = db.session.scalar(
                select(TenantAccountJoin).where(
                    TenantAccountJoin.tenant_id == tenant.id,
                    TenantAccountJoin.account_id == account.id,
                )
            )
            if joined is None:
                TenantService.create_tenant_member(tenant, account, role=cfg.LDAP_SUPER_ADMIN_ROLE)
                stats["memberships_created"] += 1
            elif joined.role != cfg.LDAP_SUPER_ADMIN_ROLE:
                joined.role = cfg.LDAP_SUPER_ADMIN_ROLE
    db.session.commit()
    logger.info("LDAP super admin sync: %s", stats)
    return stats


def _get_or_create_account_for_super_admin(upn: str) -> Account | None:
    """优先用 AccountIntegrate(provider=ldap, open_id=upn) 找, 找不到时按 UPN 调一次 LDAP 查属性后建账号.

    如果 LDAP_BIND_DN 没配或 LDAP 不可达, 返回 None.
    """
    # 1) 通过 AccountIntegrate 找
    integ = db.session.scalar(
        select(AccountIntegrate).where(
            AccountIntegrate.provider == "ldap",
            AccountIntegrate.open_id == upn,
        )
    )
    if integ:
        account = db.session.get(Account, integ.account_id)
        if account:
            return account

    # 2) 用 LDAP 查 (需要服务账号)
    if not dify_config.LDAP_BIND_DN:
        return None
    try:
        info = _ldap._lookup_user(upn)   # 复用 ldap_auth 内部接口
    except LdapServerUnavailable:
        logger.exception("LDAP unavailable while resolving super admin %s", upn)
        return None
    except _ldap.LdapError as e:
        logger.warning("LDAP error resolving super admin %s: %s", upn, e)
        return None
    if info is None:
        return None

    # 3) 找/建 Dify 账号
    account = db.session.scalar(select(Account).where(Account.email == info.email))
    if account is None:
        account = Account(
            email=info.email,
            name=info.name,
            password=None,
            password_salt=None,
            status=AccountStatus.ACTIVE,
            initialized_at=None,
        )
        db.session.add(account)
        db.session.commit()
    # 4) 记 integrate
    if not db.session.scalar(
        select(AccountIntegrate).where(
            AccountIntegrate.provider == "ldap",
            AccountIntegrate.open_id == upn,
        )
    ):
        db.session.add(AccountIntegrate(
            account_id=account.id,
            provider="ldap",
            open_id=upn,
            encrypted_token="",
        ))
        db.session.commit()
    return account
