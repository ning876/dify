"""LDAP / AD 自检命令.

用法:
  flask ldap-check                 # 自检 AD 连通性 + 关键配置
  flask ldap-check --upn xxx@EVE.Local   # 顺手用指定 UPN 试 bind 一次
  flask ldap-check --count 50      # 在 baseDN 下抽 50 个用户看数量是否正常
"""
from __future__ import annotations

import click
from ldap3.core.exceptions import LDAPException

from configs import dify_config
from libs import ldap_auth as _ldap
from libs.ldap_auth import LdapError, LdapServerUnavailable


def _ok(msg: str) -> str:
    return click.style(f"✔ {msg}", fg="green")


def _warn(msg: str) -> str:
    return click.style(f"⚠ {msg}", fg="yellow")


def _err(msg: str) -> str:
    return click.style(f"✘ {msg}", fg="red")


@click.command("ldap-check", help="LDAP/AD connectivity & configuration self-check.")
@click.option("--upn", default=None, help="Optional: try binding with this UPN to validate end-to-end login.")
@click.option("--count", default=10, help="Sample-size probe under user search base (default 10).")
def ldap_check(upn: str | None, count: int):
    cfg = dify_config

    # 1) 基础配置
    click.echo(click.style("== LDAP 配置自检 ==", bold=True))
    if not cfg.LDAP_ENABLED:
        click.echo(_err("LDAP_ENABLED=false, 本次检查只做配置打印, 不会真连 AD."))
    rows = [
        ("LDAP_SERVER", cfg.LDAP_SERVER),
        ("LDAP_DOMAIN", cfg.LDAP_DOMAIN),
        ("LDAP_BASE_DN", cfg.LDAP_BASE_DN),
        ("LDAP_USER_SEARCH_BASE", cfg.LDAP_USER_SEARCH_BASE),
        ("LDAP_USER_RDN_ATTR", cfg.LDAP_USER_RDN_ATTR),
        ("LDAP_BIND_DN", cfg.LDAP_BIND_DN or "(未配, 查询/超管同步将失败)"),
        ("LDAP_USE_STARTTLS", cfg.LDAP_USE_STARTTLS),
        ("LDAP_DEFAULT_ROLE", cfg.LDAP_DEFAULT_ROLE),
        ("LDAP_WORKSPACE_OU_INDEX", cfg.LDAP_WORKSPACE_OU_INDEX),
        ("LDAP_SUPER_ADMIN_UPNS", cfg.LDAP_SUPER_ADMIN_UPNS or "(未配)"),
        ("LDAP_BYPASS_LOCAL_EMAILS", cfg.LDAP_BYPASS_LOCAL_EMAILS or "(未配)"),
    ]
    for k, v in rows:
        click.echo(f"  {k:32s} = {v}")

    # 2) 端口连通性
    click.echo("")
    click.echo(click.style("== 网络/端口 ==", bold=True))
    try:
        import socket
        host, _, port_s = cfg.LDAP_SERVER.replace("ldap://", "").replace("ldaps://", "").partition(":")
        port = int(port_s) if port_s else 389
        with socket.create_connection((host, port), timeout=3):
            click.echo(_ok(f"TCP {host}:{port} 可达"))
    except Exception as e:
        click.echo(_err(f"TCP 不可达: {e}"))
        if not cfg.LDAP_BIND_DN:
            click.echo(_err("未配 LDAP_BIND_DN, 没法做服务账号 bind 自检, 中止."))
            return

    # 3) 服务账号 bind
    click.echo("")
    click.echo(click.style("== 服务账号 bind ==", bold=True))
    if not cfg.LDAP_BIND_DN or not cfg.LDAP_BIND_PASSWORD:
        click.echo(_warn("未配 LDAP_BIND_DN/PASSWORD, 跳过服务账号 bind 测试"))
    else:
        try:
            with _ldap._open(cfg.LDAP_BIND_DN, cfg.LDAP_BIND_PASSWORD) as c:
                click.echo(_ok(f"服务账号 {cfg.LDAP_BIND_DN} bind 成功"))
                # 3a) baseDN 解析
                try:
                    base = _ldap._resolve_base_dn()
                    click.echo(_ok(f"baseDN 解析为 {base}"))
                except LdapError as e:
                    click.echo(_err(f"baseDN 解析失败: {e}"))
                    return

                # 3b) rootDSE 看是不是真的 AD
                try:
                    if c.search("", "(objectClass=*)", search_scope="BASE", attributes=["vendorName", "forestFunctionality"]):
                        ent = c.entries[0]
                        vendor = str(ent.vendorName) if "vendorName" in ent else "(无 vendorName)"
                        click.echo(_ok(f"rootDSE vendorName = {vendor}"))
                except LDAPException as e:
                    click.echo(_warn(f"rootDSE 读失败: {e}"))

                # 3c) 抽样查询 user
                try:
                    flt = f"({cfg.LDAP_USER_RDN_ATTR}=*)"
                    base = cfg.LDAP_USER_SEARCH_BASE or _ldap._resolve_base_dn()
                    if c.search(base, flt, search_scope="SUBTREE", attributes=[cfg.LDAP_USER_RDN_ATTR], size_limit=count):
                        click.echo(_ok(f"在 {base} 下抽样查到 {len(c.entries)} 条 user 记录"))
                    else:
                        click.echo(_err(f"在 {base} 下抽样失败: {c.result.get('description')}"))
                except LDAPException as e:
                    click.echo(_err(f"抽样失败: {e}"))
        except LdapServerUnavailable as e:
            click.echo(_err(f"服务账号 bind 失败 (网络/服务): {e}"))
            return
        except LdapError as e:
            click.echo(_err(f"服务账号 bind 失败: {e}"))
            return

    # 4) end-to-end: 模拟登录
    if upn:
        click.echo("")
        click.echo(click.style(f"== 模拟登录 {upn} ==", bold=True))
        click.echo(_warn("提示: 密码不会落盘, 也请用 --password 时不要再传明文到生产"))
        pwd = click.prompt("请输入测试密码 (不会回显, 输入完回车)", hide_input=True, confirmation_prompt=False)
        try:
            info = _ldap.authenticate(upn, pwd)
            click.echo(_ok(f"bind 成功, dn={info.dn}"))
            click.echo(_ok(f"  email   = {info.email}"))
            click.echo(_ok(f"  name    = {info.name}"))
            click.echo(_ok(f"  ous     = {info.ous}"))
            click.echo(_ok(f"  ws_name = {_ldap.resolve_workspace_name(info)}"))
            click.echo(_ok(f"  is_super_admin = {_ldap.is_super_admin(upn)}"))
        except _ldap.LdapInvalidCredentials:
            click.echo(_err("凭据无效 (账号不存在或密码错)"))
        except LdapServerUnavailable as e:
            click.echo(_err(f"服务器不可达: {e}"))
        except LdapError as e:
            click.echo(_err(f"业务错误: {e}"))
    else:
        click.echo("")
        click.echo(_warn("未传 --upn, 跳过 end-to-end 模拟登录. 推荐第一次先跑:"))
        click.echo(_warn("  flask ldap-check --upn 136719@EVE.Local"))
