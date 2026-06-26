'use client'

import { useTranslation } from 'react-i18next'

const OPTIONS = [1, 7, 30] as const

export type DaysValue = typeof OPTIONS[number]

export default function DaysSelect({ value, onChange }: { value: DaysValue, onChange: (v: DaysValue) => void }) {
  const { t } = useTranslation()
  return (
    <label className="flex items-center gap-2">
      <span className="system-sm-regular text-text-tertiary">{t('days', { ns: 'platformAdmin' })}</span>
      <select
        value={value}
        onChange={e => onChange(Number(e.target.value) as DaysValue)}
        className="rounded-md border border-divider-subtle bg-components-input-bg-normal px-2 py-1 text-sm text-text-secondary"
      >
        {OPTIONS.map(d => (
          <option key={d} value={d}>
            {t(`daysOption.${d}`, { ns: 'platformAdmin' })}
          </option>
        ))}
      </select>
    </label>
  )
}
