'use client'
import type { IItem } from '@/app/components/header/account-setting/collapse'
import type { App } from '@/types/app'
import { Button } from '@langgenius/dify-ui/button'
import { Dialog, DialogContent } from '@langgenius/dify-ui/dialog'
import { toast } from '@langgenius/dify-ui/toast'
import {
  RiGraduationCapFill,
} from '@remixicon/react'
import { useQuery, useQueryClient, useSuspenseQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import AppIcon from '@/app/components/base/app-icon'
import Input from '@/app/components/base/input'
import PremiumBadge from '@/app/components/base/premium-badge'
import Collapse from '@/app/components/header/account-setting/collapse'
import { IS_CE_EDITION, validPassword } from '@/config'
import { useProviderContext } from '@/context/provider-context'
import { userProfileQueryOptions } from '@/features/account-profile/client'
import { systemFeaturesQueryOptions } from '@/features/system-features/client'
import { consoleQuery } from '@/service/client'
import {
  cancelWorkspaceRequest,
  fetchMyWorkspaceRequests,
  resubmitWorkspaceRequest,
  submitWorkspaceRequest,
  updateUserProfile,
  type WorkspaceJoinRequest,
  type WorkspaceJoinRequestRole,
} from '@/service/common'
import DeleteAccount from '../delete-account'

import AvatarWithEdit from './AvatarWithEdit'
import EmailChangeModal from './email-change-modal'

const titleClassName = `
  system-sm-semibold text-text-secondary
`
const descriptionClassName = `
  mt-1 body-xs-regular text-text-tertiary
`

export default function AccountPage() {
  const { t } = useTranslation()
  const { data: systemFeatures } = useSuspenseQuery(systemFeaturesQueryOptions())
  const { data: appList } = useQuery(consoleQuery.apps.list.queryOptions({
    input: {
      query: {
        page: 1,
        limit: 100,
        name: '',
      },
    },
  }))
  const apps = appList?.data || []
  const queryClient = useQueryClient()
  // Cache is warmed by AppContextProvider's useSuspenseQuery; this hits cache synchronously.
  const { data: userProfileResp } = useSuspenseQuery(userProfileQueryOptions())
  const userProfile = userProfileResp.profile
  const mutateUserProfile = () => queryClient.invalidateQueries({ queryKey: userProfileQueryOptions().queryKey })
  const { isEducationAccount } = useProviderContext()
  const [editNameModalVisible, setEditNameModalVisible] = useState(false)
  const [editName, setEditName] = useState('')
  const [editing, setEditing] = useState(false)
  const [editPasswordModalVisible, setEditPasswordModalVisible] = useState(false)
  const [currentPassword, setCurrentPassword] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showDeleteAccountModal, setShowDeleteAccountModal] = useState(false)
  const [showCurrentPassword, setShowCurrentPassword] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmPassword, setShowConfirmPassword] = useState(false)
  const [showUpdateEmail, setShowUpdateEmail] = useState(false)
  const [resubmitTarget, setResubmitTarget] = useState<WorkspaceJoinRequest | null>(null)
  const [resubmitRole, setResubmitRole] = useState<WorkspaceJoinRequestRole>('editor')
  const [resubmitNote, setResubmitNote] = useState('')
  const [resubmitting, setResubmitting] = useState(false)
  const [cancellingId, setCancellingId] = useState<string | null>(null)

  // LDAP 模式下才展示 workspace 申请历史
  const { data: myJoinRequestsResp } = useQuery({
    queryKey: ['account', 'my-workspace-requests'],
    queryFn: () => fetchMyWorkspaceRequests(),
    enabled: !!systemFeatures.ldap_enabled,
  })
  const myJoinRequests = myJoinRequestsResp?.requests ?? []
  const refreshJoinRequests = () => queryClient.invalidateQueries({ queryKey: ['account', 'my-workspace-requests'] })

  const openResubmit = (req: WorkspaceJoinRequest) => {
    setResubmitTarget(req)
    setResubmitRole(req.requested_role)
    setResubmitNote('')
  }
  const closeResubmit = () => {
    setResubmitTarget(null)
    setResubmitNote('')
    setResubmitRole('editor')
  }
  const handleResubmit = async () => {
    if (!resubmitTarget) return
    setResubmitting(true)
    try {
      await resubmitWorkspaceRequest(resubmitTarget.id, { role: resubmitRole, note: resubmitNote || undefined })
      toast.success('已重新提交')
      closeResubmit()
      refreshJoinRequests()
    }
    catch (e) {
      toast.error((e as Error).message)
    }
    finally {
      setResubmitting(false)
    }
  }
  const handleApply = async (tenantId: string) => {
    try {
      await submitWorkspaceRequest({ tenant_id: tenantId, role: 'normal', note: undefined })
      toast.success('已提交申请')
      refreshJoinRequests()
    }
    catch (e) {
      toast.error((e as Error).message)
    }
  }
  const handleCancelRequest = async (requestId: string) => {
    setCancellingId(requestId)
    try {
      await cancelWorkspaceRequest(requestId)
      toast.success('已撤回')
      refreshJoinRequests()
    }
    catch (e) {
      toast.error((e as Error).message)
    }
    finally {
      setCancellingId(null)
    }
  }

  const REQUEST_STATUS_BADGE: Record<string, string> = {
    pending: 'bg-state-warning-bg text-state-warning-solid',
    approved: 'bg-state-success-bg text-state-success-solid',
    rejected: 'bg-state-destructive-bg text-state-destructive-solid',
    cancelled: 'bg-components-badge-bg text-text-tertiary',
  }
  const REQUEST_STATUS_LABEL: Record<string, string> = {
    pending: '待审批',
    approved: '已通过',
    rejected: '已拒绝',
    cancelled: '已撤回',
  }
  const REQUEST_ROLE_LABEL: Record<WorkspaceJoinRequestRole, string> = {
    normal: '查看者',
    editor: '编辑者',
  }

  if (!userProfile)
    return null

  const handleEditName = () => {
    setEditNameModalVisible(true)
    setEditName(userProfile.name)
  }
  const handleSaveName = async () => {
    try {
      setEditing(true)
      await updateUserProfile({ url: 'account/name', body: { name: editName } })
      toast.success(t('actionMsg.modifiedSuccessfully', { ns: 'common' }))
      mutateUserProfile()
      setEditNameModalVisible(false)
      setEditing(false)
    }
    catch (e) {
      toast.error((e as Error).message)
      setEditing(false)
    }
  }

  const showErrorMessage = (message: string) => {
    toast.error(message)
  }
  const valid = () => {
    if (!password.trim()) {
      showErrorMessage(t('error.passwordEmpty', { ns: 'login' }))
      return false
    }
    if (!validPassword.test(password)) {
      showErrorMessage(t('error.passwordInvalid', { ns: 'login' }))
      return false
    }
    if (password !== confirmPassword) {
      showErrorMessage(t('account.notEqual', { ns: 'common' }))
      return false
    }

    return true
  }
  const resetPasswordForm = () => {
    setCurrentPassword('')
    setPassword('')
    setConfirmPassword('')
  }
  const handleSavePassword = async () => {
    if (!valid())
      return
    try {
      setEditing(true)
      await updateUserProfile({
        url: 'account/password',
        body: {
          password: currentPassword,
          new_password: password,
          repeat_new_password: confirmPassword,
        },
      })
      toast.success(t('actionMsg.modifiedSuccessfully', { ns: 'common' }))
      mutateUserProfile()
      setEditPasswordModalVisible(false)
      resetPasswordForm()
      setEditing(false)
    }
    catch (e) {
      toast.error((e as Error).message)
      setEditPasswordModalVisible(false)
      setEditing(false)
    }
  }

  const renderAppItem = (item: IItem) => {
    const { icon, icon_background, icon_type, icon_url } = item as IItem & Pick<App, 'icon' | 'icon_background' | 'icon_type' | 'icon_url'>
    return (
      <div className="flex px-3 py-1">
        <div className="mr-3">
          <AppIcon
            size="tiny"
            iconType={icon_type}
            icon={icon}
            background={icon_background}
            imageUrl={icon_url}
          />
        </div>
        <div className="mt-[3px] system-sm-medium text-text-secondary">{item.name}</div>
      </div>
    )
  }

  return (
    <>
      <div className="pt-2 pb-3">
        <h4 className="title-2xl-semi-bold text-text-primary">{t('account.myAccount', { ns: 'common' })}</h4>
      </div>
      <div className="mb-8 flex items-center rounded-xl bg-linear-to-r from-background-gradient-bg-fill-chat-bg-2 to-background-gradient-bg-fill-chat-bg-1 p-6">
        <AvatarWithEdit avatar={userProfile.avatar_url} name={userProfile.name} onSave={mutateUserProfile} size="3xl" />
        <div className="ml-4">
          <p className="system-xl-semibold text-text-primary">
            {userProfile.name}
            {isEducationAccount && (
              <PremiumBadge size="s" color="blue" className="ml-1 px-2!">
                <RiGraduationCapFill aria-hidden="true" className="mr-1 size-3" />
                <span className="system-2xs-medium">EDU</span>
              </PremiumBadge>
            )}
          </p>
          <p className="system-xs-regular text-text-tertiary">{userProfile.email}</p>
        </div>
      </div>
      <div className="mb-8">
        <div className={titleClassName}>{t('account.name', { ns: 'common' })}</div>
        <div className="mt-2 flex w-full items-center justify-between gap-2">
          <div className="flex-1 rounded-lg bg-components-input-bg-normal p-2 system-sm-regular text-components-input-text-filled">
            <span className="pl-1">{userProfile.name}</span>
          </div>
          <div className="cursor-pointer rounded-lg bg-components-button-tertiary-bg px-3 py-2 system-sm-medium text-components-button-tertiary-text" onClick={handleEditName}>
            {t('operation.edit', { ns: 'common' })}
          </div>
        </div>
      </div>
      <div className="mb-8">
        <div className={titleClassName}>{t('account.email', { ns: 'common' })}</div>
        <div className="mt-2 flex w-full items-center justify-between gap-2">
          <div className="flex-1 rounded-lg bg-components-input-bg-normal p-2 system-sm-regular text-components-input-text-filled">
            <span className="pl-1">{userProfile.email}</span>
          </div>
          {systemFeatures.enable_change_email && (
            <div className="cursor-pointer rounded-lg bg-components-button-tertiary-bg px-3 py-2 system-sm-medium text-components-button-tertiary-text" onClick={() => setShowUpdateEmail(true)}>
              {t('operation.change', { ns: 'common' })}
            </div>
          )}
        </div>
      </div>
      {
        systemFeatures.enable_email_password_login && (
          <div className="mb-8 flex justify-between gap-2">
            <div>
              <div className="mb-1 system-sm-semibold text-text-secondary">{t('account.password', { ns: 'common' })}</div>
              <div className="mb-2 body-xs-regular text-text-tertiary">{t('account.passwordTip', { ns: 'common' })}</div>
            </div>
            <Button onClick={() => setEditPasswordModalVisible(true)}>{userProfile.is_password_set ? t('account.resetPassword', { ns: 'common' }) : t('account.setPassword', { ns: 'common' })}</Button>
          </div>
        )
      }
      <div className="mb-6 border border-divider-subtle" />
      {systemFeatures.ldap_enabled && (
        <div className="mb-8">
          <div className={titleClassName}>我的工作台申请</div>
          <div className={descriptionClassName}>查看您向各工作台发起的加入申请, 状态变化后会自动刷新.</div>
          {myJoinRequests.length === 0
            ? <div className="mt-2 body-sm-regular text-text-tertiary">暂无申请记录. 切换到没有工作台状态时会跳到申请页.</div>
            : (
                <ul className="mt-3 divide-y divide-divider-subtle rounded-lg border border-divider-subtle">
                  {myJoinRequests.map(r => (
                    <li key={r.id} className="flex items-center justify-between px-4 py-3 text-sm">
                      <div>
                        <div className="font-medium text-text-primary">{r.tenant_name || r.tenant_id}</div>
                        <div className="mt-1 flex items-center gap-2 text-xs text-text-tertiary">
                          <span className={`inline-flex items-center rounded-md px-2 py-0.5 ${REQUEST_STATUS_BADGE[r.status] || ''}`}>
                            {REQUEST_STATUS_LABEL[r.status] || r.status}
                          </span>
                          <span>· {REQUEST_ROLE_LABEL[r.requested_role] || r.requested_role}</span>
                          {r.reviewed_at && <span>· {r.reviewed_at.slice(0, 10)}</span>}
                        </div>
                        {r.note && <div className="mt-1 body-xs-regular text-text-tertiary">申请理由: {r.note}</div>}
                        {r.reject_reason && <div className="mt-1 body-xs-regular text-state-destructive-solid">拒绝原因: {r.reject_reason}</div>}
                      </div>
                      <div className="flex shrink-0 items-center gap-2">
                        {r.status === 'pending' && (
                          <Button
                            variant="warning"
                            size="small"
                            loading={cancellingId === r.id}
                            onClick={() => handleCancelRequest(r.id)}
                          >
                            撤回
                          </Button>
                        )}
                        {r.status === 'rejected' && (
                          <Button variant="primary" size="small" onClick={() => openResubmit(r)}>
                            重新申请
                          </Button>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
        </div>
      )}
      <div className="mb-8">
        <div className={titleClassName}>{t('account.langGeniusAccount', { ns: 'common' })}</div>
        <div className={descriptionClassName}>{t('account.langGeniusAccountTip', { ns: 'common' })}</div>
        {!!apps.length && (
          <Collapse
            title={`${t('account.showAppLength', { ns: 'common', length: apps.length })}`}
            items={apps.map((app: App) => ({ ...app, key: app.id, name: app.name }))}
            renderItem={renderAppItem}
            wrapperClassName="mt-2"
          />
        )}
        {!IS_CE_EDITION && <Button className="mt-2 text-components-button-destructive-secondary-text" onClick={() => setShowDeleteAccountModal(true)}>{t('account.delete', { ns: 'common' })}</Button>}
      </div>
      <Dialog open={editNameModalVisible} onOpenChange={open => !open && setEditNameModalVisible(false)}>
        <DialogContent className="w-105 p-6">
          <div className="mb-6 title-2xl-semi-bold text-text-primary">{t('account.editName', { ns: 'common' })}</div>
          <div className={titleClassName}>{t('account.name', { ns: 'common' })}</div>
          <Input
            className="mt-2"
            value={editName}
            onChange={e => setEditName(e.target.value)}
          />
          <div className="mt-10 flex justify-end">
            <Button className="mr-2" onClick={() => setEditNameModalVisible(false)}>{t('operation.cancel', { ns: 'common' })}</Button>
            <Button
              disabled={editing || !editName}
              variant="primary"
              onClick={handleSaveName}
            >
              {t('operation.save', { ns: 'common' })}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
      <Dialog open={editPasswordModalVisible} onOpenChange={open => !open && (setEditPasswordModalVisible(false), resetPasswordForm())}>
        <DialogContent className="w-[420px]! p-6!">
          <div className="mb-6 title-2xl-semi-bold text-text-primary">{userProfile.is_password_set ? t('account.resetPassword', { ns: 'common' }) : t('account.setPassword', { ns: 'common' })}</div>
          {userProfile.is_password_set && (
            <>
              <div className={titleClassName}>{t('account.currentPassword', { ns: 'common' })}</div>
              <div className="relative mt-2">
                <Input
                  type={showCurrentPassword ? 'text' : 'password'}
                  value={currentPassword}
                  onChange={e => setCurrentPassword(e.target.value)}
                />
                <div className="absolute inset-y-0 right-0 flex items-center">
                  <Button
                    type="button"
                    variant="ghost"
                    onClick={() => setShowCurrentPassword(!showCurrentPassword)}
                  >
                    {showCurrentPassword ? '👀' : '😝'}
                  </Button>
                </div>
              </div>
            </>
          )}
          <div className="mt-8 system-sm-semibold text-text-secondary">
            {userProfile.is_password_set ? t('account.newPassword', { ns: 'common' }) : t('account.password', { ns: 'common' })}
          </div>
          <div className="relative mt-2">
            <Input
              type={showPassword ? 'text' : 'password'}
              value={password}
              onChange={e => setPassword(e.target.value)}
            />
            <div className="absolute inset-y-0 right-0 flex items-center">
              <Button
                type="button"
                variant="ghost"
                onClick={() => setShowPassword(!showPassword)}
              >
                {showPassword ? '👀' : '😝'}
              </Button>
            </div>
          </div>
          <div className="mt-8 system-sm-semibold text-text-secondary">{t('account.confirmPassword', { ns: 'common' })}</div>
          <div className="relative mt-2">
            <Input
              type={showConfirmPassword ? 'text' : 'password'}
              value={confirmPassword}
              onChange={e => setConfirmPassword(e.target.value)}
            />
            <div className="absolute inset-y-0 right-0 flex items-center">
              <Button
                type="button"
                variant="ghost"
                onClick={() => setShowConfirmPassword(!showConfirmPassword)}
              >
                {showConfirmPassword ? '👀' : '😝'}
              </Button>
            </div>
          </div>
          <div className="mt-10 flex justify-end">
            <Button
              className="mr-2"
              onClick={() => {
                setEditPasswordModalVisible(false)
                resetPasswordForm()
              }}
            >
              {t('operation.cancel', { ns: 'common' })}
            </Button>
            <Button
              disabled={editing}
              variant="primary"
              onClick={handleSavePassword}
            >
              {userProfile.is_password_set ? t('operation.reset', { ns: 'common' }) : t('operation.save', { ns: 'common' })}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
      {
        showDeleteAccountModal && (
          <DeleteAccount
            onCancel={() => setShowDeleteAccountModal(false)}
            onConfirm={() => setShowDeleteAccountModal(false)}
          />
        )
      }
      {/* Use conditional JSX instead of a mounted controlled Dialog so closing destroys the email-change form session. */}
      {showUpdateEmail
        ? (
            <EmailChangeModal
              onClose={() => setShowUpdateEmail(false)}
              email={userProfile.email}
            />
          )
        : null}
      <Dialog open={!!resubmitTarget} onOpenChange={open => !open && closeResubmit()}>
        <DialogContent className="w-105 p-6">
          <div className="mb-4 title-2xl-semi-bold text-text-primary">重新申请加入 「{resubmitTarget?.tenant_name || resubmitTarget?.tenant_id}」</div>
          <div className={titleClassName}>角色</div>
          <div className="mt-2 flex gap-2">
            {(['normal', 'editor'] as WorkspaceJoinRequestRole[]).map(r => (
              <button
                key={r}
                type="button"
                onClick={() => setResubmitRole(r)}
                className={`flex-1 rounded-md border px-3 py-2 text-sm ${resubmitRole === r ? 'border-components-button-primary-bg bg-components-button-primary-bg text-text-primary-on-primary' : 'border-divider-subtle text-text-secondary'}`}
              >
                {REQUEST_ROLE_LABEL[r]}
              </button>
            ))}
          </div>
          <div className="mt-4 system-sm-semibold text-text-secondary">申请理由 (可选)</div>
          <Input
            className="mt-2"
            value={resubmitNote}
            onChange={e => setResubmitNote(e.target.value)}
            placeholder="补一句说明"
          />
          <div className="mt-6 flex justify-end">
            <Button className="mr-2" onClick={closeResubmit}>取消</Button>
            <Button
              variant="primary"
              loading={resubmitting}
              onClick={handleResubmit}
            >
              提交
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </>
  )
}
