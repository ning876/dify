'use client'
import type { InvitationResult, Member } from '@/models/common'
import { Avatar } from '@langgenius/dify-ui/avatar'
import { Button } from '@langgenius/dify-ui/button'
import { Dialog, DialogContent } from '@langgenius/dify-ui/dialog'
import { toast } from '@langgenius/dify-ui/toast'
import { Tooltip, TooltipContent, TooltipTrigger } from '@langgenius/dify-ui/tooltip'
import { useQuery, useQueryClient, useSuspenseQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { NUM_INFINITE } from '@/app/components/billing/config'
import { Plan } from '@/app/components/billing/type'
import UpgradeBtn from '@/app/components/billing/upgrade-btn'
import Input from '@/app/components/base/input'
import { useAppContext } from '@/context/app-context'
import { useLocale } from '@/context/i18n'
import { useProviderContext } from '@/context/provider-context'
import { systemFeaturesQueryOptions } from '@/features/system-features/client'
import { useFormatTimeFromNow } from '@/hooks/use-format-time-from-now'
import { LanguagesSupported } from '@/i18n-config/language'
import {
  approveWorkspaceRequest,
  fetchWorkspaceJoinRequests,
  rejectWorkspaceRequest,
  type WorkspaceJoinRequest,
  type WorkspaceJoinRequestRole,
} from '@/service/common'
import { useMembers } from '@/service/use-common'
import EditWorkspaceModal from './edit-workspace-modal'
import InviteButton from './invite-button'
import InviteModal from './invite-modal'
import InvitedModal from './invited-modal'
import Operation from './operation'
import TransferOwnership from './operation/transfer-ownership'
import TransferOwnershipModal from './transfer-ownership-modal'

const MembersPage = () => {
  const { t } = useTranslation()
  const RoleMap = {
    owner: t('members.owner', { ns: 'common' }),
    admin: t('members.admin', { ns: 'common' }),
    editor: t('members.editor', { ns: 'common' }),
    dataset_operator: t('members.datasetOperator', { ns: 'common' }),
    normal: t('members.normal', { ns: 'common' }),
  }
  const locale = useLocale()

  const { userProfile, currentWorkspace, isCurrentWorkspaceOwner, isCurrentWorkspaceManager } = useAppContext()
  const { data, refetch } = useMembers()
  const { data: systemFeatures } = useSuspenseQuery(systemFeaturesQueryOptions())
  const { formatTimeFromNow } = useFormatTimeFromNow()
  const [inviteModalVisible, setInviteModalVisible] = useState(false)
  const [invitationResults, setInvitationResults] = useState<InvitationResult[]>([])
  const [invitedModalVisible, setInvitedModalVisible] = useState(false)
  const accounts = data?.accounts || []
  const { plan, enableBilling, isAllowTransferWorkspace } = useProviderContext()
  const isNotUnlimitedMemberPlan = enableBilling && plan.type !== Plan.team && plan.type !== Plan.enterprise
  const isMemberFull = enableBilling && isNotUnlimitedMemberPlan && accounts.length >= plan.total.teamMembers
  const [editWorkspaceModalVisible, setEditWorkspaceModalVisible] = useState(false)
  const [showTransferOwnershipModal, setShowTransferOwnershipModal] = useState(false)

  // LDAP 工作台申请-审批工作台
  const queryClient = useQueryClient()
  const { data: pendingJoinRequestsResp } = useQuery({
    queryKey: ['workspace', currentWorkspace?.id, 'pending-join-requests'],
    queryFn: () => fetchWorkspaceJoinRequests({ status: 'pending' }),
    enabled: !!systemFeatures.ldap_enabled && isCurrentWorkspaceManager,
  })
  const pendingJoinRequests = pendingJoinRequestsResp?.requests ?? []
  const [rejectTarget, setRejectTarget] = useState<WorkspaceJoinRequest | null>(null)
  const [rejectReason, setRejectReason] = useState('')
  const [actionId, setActionId] = useState<string | null>(null)
  const refreshJoinRequests = () => queryClient.invalidateQueries({ queryKey: ['workspace', currentWorkspace?.id, 'pending-join-requests'] })

  const handleApprove = async (req: WorkspaceJoinRequest) => {
    setActionId(req.id)
    try {
      await approveWorkspaceRequest(req.id)
      toast.success(`已批准 ${req.account_name || req.account_email}`)
      refreshJoinRequests()
      refetch()
    }
    catch (e) {
      toast.error((e as Error).message)
    }
    finally {
      setActionId(null)
    }
  }
  const openReject = (req: WorkspaceJoinRequest) => {
    setRejectTarget(req)
    setRejectReason('')
  }
  const closeReject = () => {
    setRejectTarget(null)
    setRejectReason('')
  }
  const handleReject = async () => {
    if (!rejectTarget) return
    setActionId(rejectTarget.id)
    try {
      await rejectWorkspaceRequest(rejectTarget.id, { reason: rejectReason || '未填原因' })
      toast.success('已拒绝')
      closeReject()
      refreshJoinRequests()
    }
    catch (e) {
      toast.error((e as Error).message)
    }
    finally {
      setActionId(null)
    }
  }

  const REQUEST_ROLE_LABEL_REVIEW: Record<WorkspaceJoinRequestRole, string> = {
    normal: '查看者',
    editor: '编辑者',
  }

  const canOperateMember = (account: Member) => {
    if (isCurrentWorkspaceOwner)
      return account.role !== 'owner'

    return currentWorkspace.role === 'admin' && account.role !== 'owner' && account.email !== userProfile.email
  }

  return (
    <>
      <div className="flex flex-col">
        {/* LDAP 工作台申请审批面板 (OWNER/ADMIN 可见) */}
        {systemFeatures.ldap_enabled && isCurrentWorkspaceManager && (
          <div className="mb-4 rounded-xl border border-divider-subtle bg-components-card-bg p-4">
            <div className="flex items-center justify-between">
              <div>
                <div className="system-md-semibold text-text-secondary">待我审批的加入申请</div>
                <div className="mt-1 body-xs-regular text-text-tertiary">
                  用户向本工作台发起的加入请求, 批准后会自动赋予所选角色.
                </div>
              </div>
              {pendingJoinRequests.length > 0 && (
                <span className="rounded-md bg-state-warning-bg px-2 py-0.5 text-xs text-state-warning-solid">
                  {pendingJoinRequests.length} 条待审
                </span>
              )}
            </div>
            {pendingJoinRequests.length === 0
              ? <div className="mt-3 body-sm-regular text-text-tertiary">暂无待审申请.</div>
              : (
                  <ul className="mt-3 divide-y divide-divider-subtle rounded-lg border border-divider-subtle">
                    {pendingJoinRequests.map(r => (
                      <li key={r.id} className="flex items-center justify-between px-4 py-3 text-sm">
                        <div>
                          <div className="font-medium text-text-primary">
                            {r.account_name || r.account_email || r.account_id}
                          </div>
                          <div className="mt-1 text-xs text-text-tertiary">
                            {r.account_email}
                            {r.account_email && ' · '}
                            申请角色: {REQUEST_ROLE_LABEL_REVIEW[r.requested_role] || r.requested_role}
                            {' · '}
                            {r.created_at?.slice(0, 16).replace('T', ' ')}
                          </div>
                          {r.note && <div className="mt-1 body-xs-regular text-text-tertiary">理由: {r.note}</div>}
                        </div>
                        <div className="flex shrink-0 items-center gap-2">
                          <Button
                            variant="primary"
                            size="small"
                            loading={actionId === r.id}
                            onClick={() => handleApprove(r)}
                          >
                            批准
                          </Button>
                          <Button
                            variant="secondary"
                            size="small"
                            disabled={actionId === r.id}
                            onClick={() => openReject(r)}
                          >
                            拒绝
                          </Button>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
          </div>
        )}
        <div className="mb-4 flex items-center gap-3 rounded-xl border-t-[0.5px] border-l-[0.5px] border-divider-subtle bg-linear-to-r from-background-gradient-bg-fill-chat-bg-2 to-background-gradient-bg-fill-chat-bg-1 p-3 pr-5">
          <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-components-icon-bg-blue-solid text-[20px]">
            <span className="bg-linear-to-r from-components-avatar-shape-fill-stop-0 to-components-avatar-shape-fill-stop-100 bg-clip-text font-semibold text-shadow-shadow-1 uppercase opacity-90">{currentWorkspace?.name[0]?.toLocaleUpperCase()}</span>
          </div>
          <div className="grow">
            <div className="flex items-center gap-1 system-md-semibold text-text-secondary">
              <span>{currentWorkspace?.name}</span>
              {isCurrentWorkspaceOwner && (
                <span>
                  <Tooltip>
                    <TooltipTrigger
                      render={(
                        <button
                          type="button"
                          aria-label={t('account.editWorkspaceInfo', { ns: 'common' })}
                          className="cursor-pointer rounded-md border-none bg-transparent p-1 hover:bg-black/5"
                          onClick={() => {
                            setEditWorkspaceModalVisible(true)
                          }}
                        >
                          <span
                            aria-hidden="true"
                            className="i-ri-pencil-line size-4 text-text-tertiary"
                          />
                        </button>
                      )}
                    />
                    <TooltipContent>
                      {t('account.editWorkspaceInfo', { ns: 'common' })}
                    </TooltipContent>
                  </Tooltip>
                </span>
              )}
            </div>
            <div className="mt-1 system-xs-medium text-text-tertiary">
              {enableBilling && isNotUnlimitedMemberPlan
                ? (
                    <div className="flex space-x-1">
                      <div>
                        {t('plansCommon.member', { ns: 'billing' })}
                        {locale !== LanguagesSupported[1] && accounts.length > 1 && 's'}
                      </div>
                      <div className="">{accounts.length}</div>
                      <div>/</div>
                      <div>{plan.total.teamMembers === NUM_INFINITE ? t('plansCommon.unlimited', { ns: 'billing' }) : plan.total.teamMembers}</div>
                    </div>
                  )
                : (
                    <div className="flex space-x-1">
                      <div>{accounts.length}</div>
                      <div>
                        {t('plansCommon.memberAfter', { ns: 'billing' })}
                        {locale !== LanguagesSupported[1] && accounts.length > 1 && 's'}
                      </div>
                    </div>
                  )}
            </div>

          </div>
          {isMemberFull && (
            <UpgradeBtn className="mr-2" loc="member-invite" />
          )}
          <div className="shrink-0">
            {isCurrentWorkspaceManager && <InviteButton disabled={isMemberFull} onClick={() => setInviteModalVisible(true)} />}
          </div>
        </div>
        <div className="overflow-visible lg:overflow-visible">
          <div className="flex min-w-[480px] items-center border-b border-divider-regular py-[7px]">
            <div className="grow px-3 system-xs-medium-uppercase text-text-tertiary">{t('members.name', { ns: 'common' })}</div>
            <div className="w-[104px] shrink-0 system-xs-medium-uppercase text-text-tertiary">{t('members.lastActive', { ns: 'common' })}</div>
            <div className="w-[96px] shrink-0 px-3 system-xs-medium-uppercase text-text-tertiary">{t('members.role', { ns: 'common' })}</div>
          </div>
          <div className="relative min-w-[480px]">
            {
              accounts.map(account => (
                <div key={account.id} className="flex border-b border-divider-subtle">
                  <div className="flex grow items-center px-3 py-2">
                    <Avatar avatar={account.avatar_url} size="sm" className="mr-2" name={account.name} />
                    <div className="">
                      <div className="system-sm-medium text-text-secondary">
                        {account.name}
                        {account.status === 'pending' && <span className="ml-1 system-xs-medium text-text-warning">{t('members.pending', { ns: 'common' })}</span>}
                        {userProfile.email === account.email && <span className="system-xs-regular text-text-tertiary">{t('members.you', { ns: 'common' })}</span>}
                      </div>
                      <div className="system-xs-regular text-text-tertiary">{account.email}</div>
                    </div>
                  </div>
                  <div className="flex w-[104px] shrink-0 items-center py-2 system-sm-regular text-text-secondary">{formatTimeFromNow(Number((account.last_active_at || account.created_at)) * 1000)}</div>
                  <div className="flex w-[96px] shrink-0 items-center">
                    {isCurrentWorkspaceOwner && account.role === 'owner' && isAllowTransferWorkspace && (
                      <TransferOwnership onOperate={() => setShowTransferOwnershipModal(true)}></TransferOwnership>
                    )}
                    {isCurrentWorkspaceOwner && account.role === 'owner' && !isAllowTransferWorkspace && (
                      <div className="px-3 system-sm-regular text-text-secondary">{RoleMap[account.role] || RoleMap.normal}</div>
                    )}
                    {account.role !== 'owner' && canOperateMember(account) && (
                      <Operation member={account} operatorRole={currentWorkspace.role} onOperate={refetch} />
                    )}
                    {account.role !== 'owner' && !canOperateMember(account) && (
                      <div className="px-3 system-sm-regular text-text-secondary">{RoleMap[account.role] || RoleMap.normal}</div>
                    )}
                  </div>
                </div>
              ))
            }
          </div>
        </div>
      </div>
      {
        inviteModalVisible && (
          <InviteModal
            isEmailSetup={systemFeatures.is_email_setup}
            onCancel={() => setInviteModalVisible(false)}
            onSend={(invitationResults) => {
              setInvitedModalVisible(true)
              setInvitationResults(invitationResults)
              refetch()
            }}
          />
        )
      }
      {
        invitedModalVisible && (
          <InvitedModal
            invitationResults={invitationResults}
            onCancel={() => setInvitedModalVisible(false)}
          />
        )
      }
      {
        editWorkspaceModalVisible && (
          <EditWorkspaceModal
            onCancel={() => setEditWorkspaceModalVisible(false)}
          />
        )
      }
      {showTransferOwnershipModal && (
        <TransferOwnershipModal
          show={showTransferOwnershipModal}
          onClose={() => setShowTransferOwnershipModal(false)}
        />
      )}
      <Dialog open={!!rejectTarget} onOpenChange={open => !open && closeReject()}>
        <DialogContent className="w-105 p-6">
          <div className="mb-4 title-2xl-semi-bold text-text-primary">拒绝加入申请</div>
          <div className="system-sm-regular text-text-tertiary">
            拒绝 <span className="font-medium text-text-secondary">{rejectTarget?.account_name || rejectTarget?.account_email}</span> 加入 「{currentWorkspace?.name}」?
          </div>
          <div className="mt-4 system-sm-semibold text-text-secondary">拒绝原因 (会显示给申请人)</div>
          <Input
            className="mt-2"
            value={rejectReason}
            onChange={e => setRejectReason(e.target.value)}
            maxLength={2000}
            placeholder="例: 暂时不对外开放, 后续可重新申请."
          />
          <div className="mt-6 flex justify-end">
            <Button className="mr-2" onClick={closeReject}>取消</Button>
            <Button
              variant="warning"
              loading={actionId === rejectTarget?.id}
              onClick={handleReject}
            >
              确认拒绝
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </>
  )
}

export default MembersPage
