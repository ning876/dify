'use client'

import { SearchInput } from '@/app/components/base/search-input'
import { useDebounceFn } from 'ahooks'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { fetchPlatformWorkspaces } from '@/service/common'
import DaysSelect, { type DaysValue } from './components/days-select'
import WorkspaceTable from './components/workspace-table'

export default function PlatformAdminWorkspacesPage() {
  const { t } = useTranslation()
  const [days, setDays] = useState<DaysValue>(7)
  const [keyword, setKeyword] = useState('')
  const [debouncedKeyword, setDebouncedKeyword] = useState('')
  const [page, setPage] = useState(1)

  const { run: updateKeyword } = useDebounceFn(
    (v: string) => {
      setDebouncedKeyword(v)
      setPage(1)
    },
    { wait: 300 },
  )

  const { data, isLoading } = useQuery({
    queryKey: ['platform-admin', 'workspaces', page, days, debouncedKeyword],
    queryFn: () => fetchPlatformWorkspaces({ page, limit: 20, keyword: debouncedKeyword || undefined, days }),
  })

  const items = data?.items || []
  const total = data?.total || 0
  const hasMore = data?.has_more || false

  return (
    <div className="flex grow flex-col gap-4">
      <div>
        <h1 className="title-2xl-semi-bold text-text-primary">{t('workspaces', { ns: 'platformAdmin' })}</h1>
      </div>
      <div className="flex items-center justify-between gap-3">
        <div className="max-w-[400px] grow">
          <SearchInput
            value={keyword}
            onValueChange={v => { setKeyword(v); updateKeyword(v) }}
            placeholder={t('search', { ns: 'platformAdmin' })}
          />
        </div>
        <DaysSelect value={days} onChange={setDays} />
      </div>

      {isLoading
        ? <div className="py-10 text-center text-sm text-text-tertiary">{t('loading', { ns: 'platformAdmin' })}</div>
        : <WorkspaceTable items={items} />}

      <div className="flex items-center justify-between text-sm text-text-tertiary">
        <span>{t('pageOf', { ns: 'platformAdmin', page, total: Math.max(1, Math.ceil(total / 20)) })}</span>
        <div className="flex gap-2">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => setPage(p => Math.max(1, p - 1))}
            className="rounded-md border border-divider-subtle bg-components-button-secondary-bg px-3 py-1 system-sm-medium text-text-secondary disabled:opacity-50"
          >
            {t('previous', { ns: 'platformAdmin' })}
          </button>
          <button
            type="button"
            disabled={!hasMore}
            onClick={() => setPage(p => p + 1)}
            className="rounded-md border border-divider-subtle bg-components-button-secondary-bg px-3 py-1 system-sm-medium text-text-secondary disabled:opacity-50"
          >
            {t('next', { ns: 'platformAdmin' })}
          </button>
        </div>
      </div>
    </div>
  )
}
