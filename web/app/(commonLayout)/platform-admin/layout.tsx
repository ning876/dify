import type { ReactNode } from 'react'

export default function PlatformAdminLayout({ children }: { children: ReactNode }) {
  return <div className="mx-auto flex h-full w-full max-w-[1280px] flex-col px-8 py-6">{children}</div>
}
