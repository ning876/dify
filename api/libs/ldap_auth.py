"""LDAP / Active Directory 认证与属性查询。

设计原则:
- 密码不在 Dify 落地。bind 完即丢。
- AD 接受 UPN 直接做 bind DN (简单认证 + 366 端口明文)。
- 查询属性需要管理账号 (LDAP_BIND_DN) 或匿名 (看 AD 策略)。
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from ldap3 import Server, Connection, SIMPLE, SUBTREE
from ldap3.core.exceptions import LDAPBindError, LDAPException
from ldap3.utils.conv import escape_filter_chars

from configs import dify_config

logger = logging.getLogger(__name__)


class LdapError(Exception):
    """LDAP 业务错误 (用户友好)."""


class LdapInvalidCredentials(LdapError):
    pass


class LdapServerUnavailable(LdapError):
    pass


@dataclass
class LdapUserInfo:
    """从 AD 拿到的用户原始信息 + 解析出的 OU 链."""

    upn: str                 # 登录用的 UPN, 如 136719@EVE.Local
    dn: str                  # 用户完整 DN
    sam_account: str | None  # 短账号, 如 136719
    email: str | None        # 真实邮箱 (mail 属性)
    name: str                # displayName
    member_of_dns: list[str] = field(default_factory=list)
    ous: list[str] = field(default_factory=list)   # DN 上的 OU 链, 从顶层到最深


# ---------------------- 工具 ----------------------

def _derive_base_dn(domain: str) -> str:
    return ",".join(f"dc={p}" for p in domain.split("."))


def _resolve_base_dn() -> str:
    cfg = dify_config
    if cfg.LDAP_BASE_DN:
        return cfg.LDAP_BASE_DN
    if cfg.LDAP_DOMAIN:
        return _derive_base_dn(cfg.LDAP_DOMAIN)
    raise LdapError("LDAP_BASE_DN 和 LDAP_DOMAIN 都没配置")


def _server() -> Server:
    return Server(dify_config.LDAP_SERVER, get_info=None, connect_timeout=5)


def _open(bind_dn: str | None = None, bind_pw: str | None = None) -> Connection:
    """打开连接, 失败抛 LdapServerUnavailable."""
    try:
        conn = Connection(
            _server(),
            user=bind_dn,
            password=bind_pw,
            authentication=SIMPLE,
            auto_bind=True,
            read_only=False,
        )
        if dify_config.LDAP_USE_STARTTLS:
            conn.start_tls()
        return conn
    except LDAPException as e:
        logger.exception("LDAP connect failed")
        raise LdapServerUnavailable(str(e)) from e


def _admin_conn() -> Connection:
    """用配置里的服务账号开连接 (供查询用)."""
    cfg = dify_config
    if not cfg.LDAP_BIND_DN or not cfg.LDAP_BIND_PASSWORD:
        raise LdapError("LDAP_BIND_DN/LDAP_BIND_PASSWORD 未配置, 无法查询用户属性")
    return _open(cfg.LDAP_BIND_DN, cfg.LDAP_BIND_PASSWORD)


def _norm_upn(username: str) -> str:
    """把用户输入转成 UPN. 短账号自动补 @DOMAIN."""
    username = (username or "").strip()
    if "@" in username:
        return username
    if dify_config.LDAP_DOMAIN:
        return f"{username}@{dify_config.LDAP_DOMAIN}"
    return username


def _extract_ous(dn: str) -> list[str]:
    """从 DN 上倒序抽 ou, 顶层在前."""
    ous = re.findall(r"OU=([^,]+)", dn, flags=re.IGNORECASE)
    return list(reversed(ous))


# ---------------------- 公开 API ----------------------

def authenticate(username: str, password: str) -> LdapUserInfo:
    """登录入口: 用 UPN + 密码做 bind, 凭据有效后再查属性.

    - username: 员工输入, 可以是 UPN (xxx@eve.local) 或短账号 (会自动拼 UPN)
    - password: 员工输入, bind 完即丢
    """
    if not password:
        raise LdapInvalidCredentials("empty password")

    upn = _norm_upn(username)

    # 1) 用 UPN + 密码做 bind —— AD 直接接受 UPN 做 bind DN
    conn = None
    try:
        conn = _open(bind_dn=upn, bind_pw=password)
    except LDAPBindError as e:
        raise LdapInvalidCredentials(str(e)) from e
    except LdapServerUnavailable:
        raise
    except LDAPException as e:
        logger.warning("LDAP bind unexpected: %s", e)
        raise LdapInvalidCredentials("invalid credentials") from e
    finally:
        try:
            if conn is not None:
                conn.unbind()
        except Exception:
            pass

    # 2) 凭据合法后, 用管理账号拉属性
    info = _lookup_user(upn)
    if info is None:
        # bind 通过但查不到 (理论上不应该), 当作无效
        raise LdapInvalidCredentials("user not found in directory")
    return info


def _lookup_user(upn: str) -> LdapUserInfo | None:
    """根据 UPN 在 AD 里查用户, 返回 LdapUserInfo. 需要服务账号."""
    cfg = dify_config
    base = cfg.LDAP_USER_SEARCH_BASE or _resolve_base_dn()
    flt = f"({cfg.LDAP_USER_RDN_ATTR}={escape_filter_chars(upn)})"
    attrs = [
        cfg.LDAP_ATTR_EMAIL,
        cfg.LDAP_ATTR_NAME,
        cfg.LDAP_ATTR_SAMACCOUNT,
        cfg.LDAP_ATTR_MEMBER_OF,
        "distinguishedName",
    ]
    try:
        with _admin_conn() as conn:
            ok = conn.search(
                search_base=base,
                search_filter=flt,
                search_scope=SUBTREE,
                attributes=attrs,
                size_limit=1,
            )
            if not ok or not conn.entries:
                return None
            e = conn.entries[0]
            member_of = list(getattr(e.memberOf, "values", []) or []) if "memberOf" in e else []
            return LdapUserInfo(
                upn=upn,
                dn=str(e.entry_dn),
                sam_account=str(getattr(e, cfg.LDAP_ATTR_SAMACCOUNT).value)
                if cfg.LDAP_ATTR_SAMACCOUNT in e and getattr(e, cfg.LDAP_ATTR_SAMACCOUNT).value
                else None,
                email=str(getattr(e, cfg.LDAP_ATTR_EMAIL).value)
                if cfg.LDAP_ATTR_EMAIL in e and getattr(e, cfg.LDAP_ATTR_EMAIL).value
                else upn,
                name=str(getattr(e, cfg.LDAP_ATTR_NAME).value)
                if cfg.LDAP_ATTR_NAME in e and getattr(e, cfg.LDAP_ATTR_NAME).value
                else (upn.split("@")[0]),
                member_of_dns=member_of,
                ous=_extract_ous(str(e.entry_dn)),
            )
    except LdapError:
        raise
    except LDAPException as e:
        raise LdapServerUnavailable(str(e)) from e


def resolve_workspace_name(info: LdapUserInfo) -> str | None:
    """根据 LDAP_WORKSPACE_OU_INDEX 选 OU 当 workspace 名."""
    cfg = dify_config
    if not info.ous:
        return None
    idx = cfg.LDAP_WORKSPACE_OU_INDEX
    if idx == -1:
        return info.ous[-1]   # 最深
    if idx < 0:
        idx = len(info.ous) + idx
    if 0 <= idx < len(info.ous):
        return info.ous[idx]
    return info.ous[-1]


def is_super_admin(upn: str) -> bool:
    cfg = dify_config
    if not cfg.LDAP_SUPER_ADMIN_UPNS:
        return False
    upn_l = upn.lower()
    for raw in cfg.LDAP_SUPER_ADMIN_UPNS.split(","):
        if raw.strip().lower() == upn_l:
            return True
    return False


def is_bypass_local(email: str) -> bool:
    """白名单: 某些账号走原生 Dify 密码登录 (用于超管/IT)."""
    cfg = dify_config
    if not cfg.LDAP_BYPASS_LOCAL_EMAILS or not email:
        return False
    e = email.lower()
    for raw in cfg.LDAP_BYPASS_LOCAL_EMAILS.split(","):
        if raw.strip().lower() == e:
            return True
    return False
