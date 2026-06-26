'use client'

import { Avatar } from '@langgenius/dify-ui/avatar'
import { useTranslation } from 'react-i18next'
import type { MemberLoginRow } from '@/models/common'

function formatDateTime(ts: number | null): string {
  if (!ts) return '—'
  const d = new Date(ts * 1000)
  return d.toISOString().slice(0, 16).replace('T', ' ')
}

export default function MemberLoginTable({ items }: { items: MemberLoginRow[] }) {
  const { t } = useTranslation()
  return (
    <div className="overflow-visible rounded-lg border border-divider-subtle">
      <div className="flex min-w-[920px] items-center border-b border-divider-regular bg-components-input-bg-normal py-2">
        <div className="w-[220px] shrink-0 px-3 system-xs-medium-uppercase text-text-tertiary">{t('columns.name', { ns: 'platformAdmin' })}</div>
        <div className="grow px-2 system-xs-medium-uppercase text-text-tertiary">{t('columns.email', { ns: 'platformAdmin' })}</div>
        <div className="w-[100px] shrink-0 px-2 system-xs-medium-uppercase text-text-tertiary">{t('columns.role', { ns: 'platformAdmin' })}</div>
        <div className="w-[150px] shrink-0 px-2 system-xs-medium-uppercase text-text-tertiary">{t('columns.lastLogin', { ns: 'platformAdmin' })}</div>
        <div className="w-[130px] shrink-0 px-2 system-xs-medium-uppercase text-text-tertiary">{t('columns.lastLoginIp', { ns: 'platformAdmin' })}</div>
        <div className="w-[90px] shrink-0 px-3 text-right system-xs-medium-uppercase text-text-tertiary">{t('columns.loginsInWindow', { ns: 'platformAdmin' })}</div>
      </div>
      {items.length === 0
        ? <div className="px-4 py-10 text-center text-sm text-text-tertiary">{t('emptyMembers', { ns: 'platformAdmin' })}</div>
        : items.map(m => (
            <div key={m.id} className="flex min-w-[920px] items-center border-b border-divider-subtle">
              <div className="flex w-[220px] shrink-0 items-center gap-2 px-3 py-2">
                <Avatar avatar={m.avatar_url} size="sm" name={m.name || m.email} />
                <div className="min-w-0">
                  <div className="truncate system-sm-medium text-text-secondary">{m.name || m.email}</div>
                  {m.status !== 'active' && (
                    <div className="system-xs-regular text-state-warning-solid">{m.status}</div>
                  )}
                </div>
              </div>
              <div className="grow truncate px-2 py-2 system-sm-regular text-text-tertiary">{m.email}</div>
              <div className="w-[100px] shrink-0 px-2 py-2 system-sm-regular text-text-secondary">{m.role}</div>
              <div className="w-[150px] shrink-0 px-2 py-2 system-xs-regular text-text-tertiary">{formatDateTime(m.last_login_at)}</div>
              <div className="w-[130px] shrink-0 truncate px-2 py-2 system-xs-regular text-text-tertiary">{m.last_login_ip || '—'}</div>
              <div className="w-[90px] shrink-0 px-3 py-2 text-right system-sm-medium text-text-secondary">{m.logins_in_window}</div>
            </div>
          ))}
    </div>
  )
}
