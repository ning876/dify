// 申请加入 workspace 落地页 (LDAP 用户 0 tenants 时的入口).
// 独立 layout, 故意不引入 AppContextProvider -- 当前页不依赖 current_tenant.

import type { ReactNode } from 'react'

export default function ApplyWorkspaceLayout({ children }: { children: ReactNode }) {
  return <div className="min-h-screen bg-background-default">{children}</div>
}
