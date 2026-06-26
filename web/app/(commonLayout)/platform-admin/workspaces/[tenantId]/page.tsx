'use client'

import { useQuery } from '@tanstack/react-query'
import Link from '@/next/link'
import { useParams } from '@/next/navigation'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { fetchWorkspaceMemberLogins } from '@/service/common'
import DaysSelect, { type DaysValue } from '../components/days-select'
import MemberLoginTable from '../components/member-login-table'

export default function PlatformAdminMemberLoginsPage() {
  const { t } = useTranslation()
  const params = useParams<{ tenantId: string }>()
  const tenantId = params?.tenantId || ''
  const [days, setDays] = useState<DaysValue>(7)

  const { data, isLoading } = useQuery({
    queryKey: ['platform-admin', 'member-logins', tenantId, days],
    queryFn: () => fetchWorkspaceMemberLogins(tenantId, { days }),
    enabled: !!tenantId,
  })

  return (
    <div className="flex grow flex-col gap-4">
      <div className="flex items-center gap-3">
        <Link
          href="/platform-admin/workspaces"
          className="system-sm-medium text-text-tertiary hover:text-text-secondary"
        >
          ← {t('back', { ns: 'platformAdmin' })}
        </Link>
      </div>
      <div className="flex items-center justify-between gap-3">
        <h1 className="title-2xl-semi-bold text-text-primary">
          {data?.tenant?.name || t('loading', { ns: 'platformAdmin' })}
        </h1>
        <DaysSelect value={days} onChange={setDays} />
      </div>

      {isLoading
        ? <div className="py-10 text-center text-sm text-text-tertiary">{t('loading', { ns: 'platformAdmin' })}</div>
        : <MemberLoginTable items={data?.accounts || []} />}
    </div>
  )
}
