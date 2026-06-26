'use client'

import { Button } from '@langgenius/dify-ui/button'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useRouter } from '@/next/navigation'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { userProfileQueryOptions } from '@/features/account-profile/client'
import { useLogout } from '@/service/use-logout'
import {
  cancelWorkspaceRequest,
  fetchDiscoverableWorkspaces,
  fetchMyWorkspaceRequests,
  resubmitWorkspaceRequest,
  submitWorkspaceRequest,
  type DiscoverableWorkspaceItem,
  type WorkspaceJoinRequest,
  type WorkspaceJoinRequestRole,
} from '@/service/common'

const STATUS_LABELS: Record<string, string> = {
  member: '已加入',
  pending: '待审批',
  approved: '已通过',
  rejected: '已拒绝',
  cancelled: '已撤回',
  none: '未申请',
}

const ROLE_LABELS: Record<WorkspaceJoinRequestRole, string> = {
  normal: '查看者 (只读)',
  editor: '编辑者 (可建应用)',
}

export default function ApplyWorkspacePage() {
  const { t } = useTranslation()
  const router = useRouter()
  const queryClient = useQueryClient()
  const { data: user } = useQuery({ ...userProfileQueryOptions(), retry: false })
  const { data: discoverable, isLoading: isLoadingDiscoverable } = useQuery({
    queryKey: ['apply-workspace', 'discoverable'],
    queryFn: () => fetchDiscoverableWorkspaces(),
  })
  const { data: myRequests } = useQuery({
    queryKey: ['apply-workspace', 'my-requests'],
    queryFn: () => fetchMyWorkspaceRequests(),
  })
  const { logout } = useLogout()

  const [openItem, setOpenItem] = useState<DiscoverableWorkspaceItem | null>(null)
  const [selectedRole, setSelectedRole] = useState<WorkspaceJoinRequestRole>('editor')
  const [note, setNote] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [cancellingId, setCancellingId] = useState<string | null>(null)

  const refreshAll = () => {
    queryClient.invalidateQueries({ queryKey: ['apply-workspace'] })
  }

  const closeModal = () => {
    setOpenItem(null)
    setActionError(null)
    setNote('')
    setSelectedRole('editor')
  }

  const openApplyModal = (item: DiscoverableWorkspaceItem) => {
    setOpenItem(item)
    setActionError(null)
    setNote('')
    setSelectedRole('editor')
  }

  const handleSubmit = async () => {
    if (!openItem) return
    setActionError(null)
    setSubmitting(true)
    try {
      await submitWorkspaceRequest({ tenant_id: openItem.id, role: selectedRole, note: note || undefined })
      closeModal()
      refreshAll()
    }
    catch (e: any) {
      setActionError(e?.message || '提交失败')
    }
    finally {
      setSubmitting(false)
    }
  }

  const handleResubmit = async () => {
    if (!openItem?.request_id) return
    setActionError(null)
    setSubmitting(true)
    try {
      await resubmitWorkspaceRequest(openItem.request_id, { role: selectedRole, note: note || undefined })
      closeModal()
      refreshAll()
    }
    catch (e: any) {
      setActionError(e?.message || '重提失败')
    }
    finally {
      setSubmitting(false)
    }
  }

  const handleCancel = async (requestId: string) => {
    setActionError(null)
    setCancellingId(requestId)
    try {
      await cancelWorkspaceRequest(requestId)
      refreshAll()
    }
    catch (e: any) {
      setActionError(e?.message || '撤回失败')
    }
    finally {
      setCancellingId(null)
    }
  }

  return (
    <div className="flex min-h-screen flex-col">
      <header className="flex items-center justify-between border-b border-divider-subtle px-6 py-3">
        <div className="flex items-center gap-3">
          <span className="text-lg font-semibold text-text-primary">Dify</span>
          <span className="rounded-md bg-components-badge-bg px-2 py-0.5 text-xs text-text-secondary">工作台申请</span>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-sm text-text-secondary">{user?.email}</span>
          <Button variant="ghost" size="small" onClick={() => logout()}>退出登录</Button>
        </div>
      </header>

      <main className="mx-auto w-full max-w-4xl grow px-6 py-10">
        <h1 className="title-2xl-semi-bold text-text-primary">申请加入工作台</h1>
        <p className="mt-2 body-md-regular text-text-tertiary">
          您的账号已激活, 但还没加入任何工作台. 请从下方列表挑一个工作台申请, 等待管理员审批后即可使用.
        </p>

        {actionError && (
          <div className="mt-4 rounded-lg border border-state-destructive-border bg-state-destructive-bg px-4 py-2 text-sm text-text-destructive">
            {actionError}
          </div>
        )}

        {myRequests && myRequests.requests.length > 0 && (
          <section className="mt-8">
            <h2 className="title-lg-semi-bold text-text-primary">我的申请历史</h2>
            <ul className="mt-3 divide-y divide-divider-subtle rounded-lg border border-divider-subtle">
              {myRequests.requests.map(r => (
                <li key={r.id} className="flex items-center justify-between px-4 py-3 text-sm">
                  <div>
                    <span className="font-medium text-text-primary">{r.tenant_name || r.tenant_id}</span>
                    <span className="ml-2 text-text-tertiary">· {ROLE_LABELS[r.requested_role] || r.requested_role}</span>
                    {r.note && <div className="mt-1 text-text-tertiary">{r.note}</div>}
                    {r.reject_reason && (
                      <div className="mt-1 text-state-destructive">拒绝原因: {r.reject_reason}</div>
                    )}
                  </div>
                  <div className="flex items-center gap-3">
                    <StatusBadge status={r.status} />
                    <span className="text-text-tertiary">{r.created_at?.slice(0, 16).replace('T', ' ')}</span>
                    {r.status === 'pending' && (
                      <Button
                        variant="warning"
                        size="small"
                        loading={cancellingId === r.id}
                        onClick={() => handleCancel(r.id)}
                      >
                        撤回
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </section>
        )}

        <section className="mt-8">
          <h2 className="title-lg-semi-bold text-text-primary">可申请工作台</h2>
          {isLoadingDiscoverable && <p className="mt-3 text-text-tertiary">加载中...</p>}
          {discoverable && discoverable.workspaces.length === 0 && (
            <p className="mt-3 text-text-tertiary">暂无可申请的工作台, 请联系平台管理员创建.</p>
          )}
          {discoverable && discoverable.workspaces.length > 0 && (
            <ul className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
              {discoverable.workspaces.map(w => (
                <li
                  key={w.id}
                  className="flex items-center justify-between rounded-lg border border-divider-subtle bg-components-card-bg px-4 py-3"
                >
                  <div>
                    <div className="font-medium text-text-primary">{w.name}</div>
                    <div className="mt-1 flex items-center text-xs text-text-tertiary">
                      <StatusBadge status={w.status} />
                      {w.status === 'rejected' && w.reject_reason && (
                        <span className="ml-2">拒绝原因: {w.reject_reason}</span>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {w.status === 'none' && (
                      <Button variant="primary" size="small" onClick={() => openApplyModal(w)}>
                        申请加入
                      </Button>
                    )}
                    {w.status === 'rejected' && (
                      <Button variant="primary" size="small" onClick={() => openApplyModal(w)}>
                        重新申请
                      </Button>
                    )}
                    {w.status === 'pending' && w.request_id && (
                      <Button
                        variant="warning"
                        size="small"
                        loading={cancellingId === w.request_id}
                        onClick={() => handleCancel(w.request_id!)}
                      >
                        撤回申请
                      </Button>
                    )}
                    {w.status === 'member' && (
                      <Button variant="secondary" size="small" onClick={() => router.replace('/')}>
                        进入
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </main>

      {openItem && (
        <Modal onClose={closeModal}>
          <h2 className="title-lg-semi-bold text-text-primary">
            {openItem.status === 'rejected' ? '重新申请加入' : '申请加入'} 「{openItem.name}」
          </h2>
          <p className="mt-1 text-sm text-text-tertiary">选一个角色, 并简单说明下你的使用场景, 审批会更快.</p>
          <div className="mt-4 space-y-3">
            <div>
              <label className="system-sm-medium text-text-secondary">角色</label>
              <div className="mt-2 flex gap-2">
                {(['normal', 'editor'] as WorkspaceJoinRequestRole[]).map(r => (
                  <button
                    key={r}
                    type="button"
                    onClick={() => setSelectedRole(r)}
                    className={`flex-1 rounded-md border px-3 py-2 text-sm ${selectedRole === r ? 'border-components-button-primary-bg bg-components-button-primary-bg text-text-primary-on-primary' : 'border-divider-subtle text-text-secondary hover:border-components-button-primary-bg'}`}
                  >
                    {ROLE_LABELS[r]}
                  </button>
                ))}
              </div>
            </div>
            <div>
              <label className="system-sm-medium text-text-secondary">申请理由 (可选)</label>
              <textarea
                value={note}
                onChange={e => setNote(e.target.value)}
                maxLength={2000}
                rows={4}
                placeholder="例: 我是基础架构部新人, 想用 Dify 搭一个内部知识库检索."
                className="mt-2 w-full rounded-md border border-divider-subtle bg-components-input-bg-normal px-3 py-2 text-sm"
              />
            </div>
            {actionError && (
              <div className="rounded-md border border-state-destructive-border bg-state-destructive-bg px-3 py-2 text-sm text-text-destructive">
                {actionError}
              </div>
            )}
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={closeModal}>取消</Button>
              <Button
                variant="primary"
                loading={submitting}
                onClick={openItem.status === 'rejected' ? handleResubmit : handleSubmit}
              >
                提交
              </Button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  )
}

function StatusBadge({ status }: { status: string }) {
  const cls =
    status === 'member' || status === 'approved'
      ? 'bg-state-success-bg text-state-success-solid'
      : status === 'pending'
        ? 'bg-state-warning-bg text-state-warning-solid'
        : status === 'rejected'
          ? 'bg-state-destructive-bg text-state-destructive-solid'
          : 'bg-components-badge-bg text-text-tertiary'
  return (
    <span className={`inline-flex items-center rounded-md px-2 py-0.5 text-xs ${cls}`}>
      {STATUS_LABELS[status] || status}
    </span>
  )
}

function Modal({ children, onClose }: { children: React.ReactNode, onClose: () => void }) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-mask-background backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md rounded-xl bg-components-card-bg p-6 shadow-lg"
        onClick={e => e.stopPropagation()}
      >
        {children}
      </div>
    </div>
  )
}
