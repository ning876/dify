from libs.exception import BaseHTTPException


class RepeatPasswordNotMatchError(BaseHTTPException):
    error_code = "repeat_password_not_match"
    description = "New password and repeat password does not match."
    code = 400


class CurrentPasswordIncorrectError(BaseHTTPException):
    error_code = "current_password_incorrect"
    description = "Current password is incorrect."
    code = 400


class InvalidInvitationCodeError(BaseHTTPException):
    error_code = "invalid_invitation_code"
    description = "Invalid invitation code."
    code = 400


class AccountAlreadyInitedError(BaseHTTPException):
    error_code = "account_already_inited"
    description = "The account has been initialized. Please refresh the page."
    code = 400


class AccountNotInitializedError(BaseHTTPException):
    error_code = "account_not_initialized"
    description = "The account has not been initialized yet. Please proceed with the initialization process first."
    code = 400


class InvalidAccountDeletionCodeError(BaseHTTPException):
    error_code = "invalid_account_deletion_code"
    description = "Invalid account deletion code."
    code = 400


# -------- LDAP 申请-审批工作流错误 --------

class WorkspaceJoinRequestNotFoundError(BaseHTTPException):
    error_code = "workspace_join_request_not_found"
    description = "Workspace join request not found."
    code = 404


class WorkspaceJoinRequestDuplicatePendingError(BaseHTTPException):
    error_code = "workspace_join_request_duplicate_pending"
    description = "You already have a pending request for this workspace."
    code = 409


class WorkspaceJoinRequestAlreadyMemberError(BaseHTTPException):
    error_code = "workspace_join_request_already_member"
    description = "You are already a member of this workspace."
    code = 409


class WorkspaceJoinRequestInvalidRoleError(BaseHTTPException):
    error_code = "workspace_join_request_invalid_role"
    description = "Invalid role. Must be one of: normal, editor."
    code = 400


class WorkspaceJoinRequestPermissionDeniedError(BaseHTTPException):
    error_code = "workspace_join_request_permission_denied"
    description = "You are not allowed to review this request."
    code = 403


class WorkspaceJoinRequestInvalidStatusTransitionError(BaseHTTPException):
    error_code = "workspace_join_request_invalid_status_transition"
    description = "The request is in a state that does not allow this action."
    code = 409
