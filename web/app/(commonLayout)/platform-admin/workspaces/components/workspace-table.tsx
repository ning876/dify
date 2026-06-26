'use client'

import { useTranslation } from 'react-i18next'
import Link from '@/next/link'
import type { PlatformWorkspaceRow } from '@/models/common'

function formatDate(ts: number | null): string {
  if (!ts) return '—'
  // 后端返回 Unix 秒, JS Date 需毫秒
  const d = new Date(ts * 1000)
  return d.toISOString().slice(0, 10)
}

export default function WorkspaceTable({ items }: { items: PlatformWorkspaceRow[] }) {
  const { t } = useTranslation()
  return (
    <div className="overflow-visible rounded-lg border border-divider-subtle">
      <div className="flex min-w-[820px] items-center border-b border-divider-regular bg-components-input-bg-normal py-2">
        <div className="grow px-4 system-xs-medium-uppercase text-text-tertiary">{t('columns.name', { ns: 'platformAdmin' })}</div>
        <div className="w-[180px] shrink-0 px-3 system-xs-medium-uppercase text-text-tertiary">{t('columns.owner', { ns: 'platformAdmin' })}</div>
        <div className="w-[80px] shrink-0 px-2 text-right system-xs-medium-uppercase text-text-tertiary">{t('columns.members', { ns: 'platformAdmin' })}</div>
        <div className="w-[80px] shrink-0 px-2 text-right system-xs-medium-uppercase text-text-tertiary">{t('columns.apps', { ns: 'platformAdmin' })}</div>
        <div className="w-[110px] shrink-0 px-2 text-right system-xs-medium-uppercase text-text-tertiary">{t('columns.apiCalls', { ns: 'platformAdmin' })}</div>
        <div className="w-[120px] shrink-0 px-3 system-xs-medium-uppercase text-text-tertiary">{t('columns.createdAt', { ns: 'platformAdmin' })}</div>
      </div>
      {items.length === 0
        ? <div className="px-4 py-10 text-center text-sm text-text-tertiary">{t('empty', { ns: 'platformAdmin' })}</div>
        : items.map(w => (
            <Link
              key={w.id}
              href={`/platform-admin/workspaces/${w.id}`}
              className="flex min-w-[820px] cursor-pointer items-center border-b border-divider-subtle transition-colors hover:bg-state-base-hover"
            >
              <div className="grow px-4 py-3">
                <div className="system-sm-medium text-text-secondary">{w.name}</div>
                <div className="mt-0.5 system-xs-regular text-text-tertiary">{w.plan} · {w.status}</div>
              </div>
              <div className="w-[180px] shrink-0 truncate px-3 py-3 system-sm-regular text-text-tertiary">
                {w.owner ? `${w.owner.name || w.owner.email} (${w.owner.role})` : '—'}
              </div>
              <div className="w-[80px] shrink-0 px-2 py-3 text-right system-sm-regular text-text-secondary">{w.member_count}</div>
              <div className="w-[80px] shrink-0 px-2 py-3 text-right system-sm-regular text-text-secondary">{w.app_count}</div>
              <div className="w-[110px] shrink-0 px-2 py-3 text-right system-sm-medium text-text-secondary">{w.api_call_count.toLocaleString()}</div>
              <div className="w-[120px] shrink-0 px-3 py-3 system-xs-regular text-text-tertiary">
                {formatDate(w.created_at)}
              </div>
            </Link>
          ))}
    </div>
  )
}
