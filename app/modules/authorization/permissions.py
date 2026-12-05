from enum import StrEnum


class RoleCode(StrEnum):
    EMPLOYEE = "employee"
    MANAGER = "manager"
    HR_ADMIN = "hr_admin"
    SUPER_ADMIN = "super_admin"


class PermissionCode(StrEnum):
    DASHBOARD_READ = "dashboard:read"
    PROFILE_READ_OWN = "profile:read_own"
    PROFILE_UPDATE_OWN = "profile:update_own"
    EMPLOYEES_READ_TEAM = "employees:read_team"
    EMPLOYEES_READ_ALL = "employees:read_all"
    EMPLOYEES_WRITE = "employees:write"
    INVITATIONS_MANAGE = "invitations:manage"
    ROLES_READ = "roles:read"
    ROLES_ASSIGN = "roles:assign"
    SETTINGS_READ = "settings:read"
    SETTINGS_WRITE = "settings:write"
    ATTENDANCE_OWN = "attendance:own"
    ATTENDANCE_READ_TEAM = "attendance:read_team"
    ATTENDANCE_READ_ALL = "attendance:read_all"
    ATTENDANCE_ADJUST_APPROVE = "attendance:adjust_approve"
    LEAVE_OWN = "leave:own"
    LEAVE_APPROVE_MANAGER = "leave:approve_manager"
    LEAVE_APPROVE_HR = "leave:approve_hr"
    PAYSLIPS_READ_OWN = "payslips:read_own"
    PAYROLL_ADMINISTER = "payroll:administer"
    TASKS_PARTICIPATE = "tasks:participate"
    TASKS_MANAGE = "tasks:manage"
    PROJECTS_PARTICIPATE = "projects:participate"
    PROJECTS_MANAGE = "projects:manage"
    ANNOUNCEMENTS_READ = "announcements:read"
    ANNOUNCEMENTS_MANAGE = "announcements:manage"
    DOCUMENTS_READ_AUTHORIZED = "documents:read_authorized"
    DOCUMENTS_UPLOAD_PERSONAL = "documents:upload_personal"
    DOCUMENTS_MANAGE_ALL = "documents:manage_all"
    PERFORMANCE_OWN = "performance:own"
    PERFORMANCE_REVIEW_MANAGER = "performance:review_manager"
    PERFORMANCE_MANAGE_CYCLES = "performance:manage_cycles"
    NOTIFICATIONS_OWN = "notifications:own"


ROLE_PERMISSION_MATRIX: dict[RoleCode, frozenset[PermissionCode]] = {
    RoleCode.EMPLOYEE: frozenset(
        {
            PermissionCode.DASHBOARD_READ,
            PermissionCode.PROFILE_READ_OWN,
            PermissionCode.PROFILE_UPDATE_OWN,
            PermissionCode.ATTENDANCE_OWN,
            PermissionCode.LEAVE_OWN,
            PermissionCode.PAYSLIPS_READ_OWN,
            PermissionCode.TASKS_PARTICIPATE,
            PermissionCode.PROJECTS_PARTICIPATE,
            PermissionCode.ANNOUNCEMENTS_READ,
            PermissionCode.DOCUMENTS_READ_AUTHORIZED,
            PermissionCode.DOCUMENTS_UPLOAD_PERSONAL,
            PermissionCode.PERFORMANCE_OWN,
            PermissionCode.NOTIFICATIONS_OWN,
        }
    ),
    RoleCode.MANAGER: frozenset(
        {
            PermissionCode.DASHBOARD_READ,
            PermissionCode.PROFILE_READ_OWN,
            PermissionCode.PROFILE_UPDATE_OWN,
            PermissionCode.EMPLOYEES_READ_TEAM,
            PermissionCode.ATTENDANCE_OWN,
            PermissionCode.ATTENDANCE_READ_TEAM,
            PermissionCode.LEAVE_OWN,
            PermissionCode.LEAVE_APPROVE_MANAGER,
            PermissionCode.PAYSLIPS_READ_OWN,
            PermissionCode.TASKS_PARTICIPATE,
            PermissionCode.TASKS_MANAGE,
            PermissionCode.PROJECTS_PARTICIPATE,
            PermissionCode.PROJECTS_MANAGE,
            PermissionCode.ANNOUNCEMENTS_READ,
            PermissionCode.DOCUMENTS_READ_AUTHORIZED,
            PermissionCode.DOCUMENTS_UPLOAD_PERSONAL,
            PermissionCode.PERFORMANCE_OWN,
            PermissionCode.PERFORMANCE_REVIEW_MANAGER,
            PermissionCode.NOTIFICATIONS_OWN,
        }
    ),
    RoleCode.HR_ADMIN: frozenset(
        {
            PermissionCode.DASHBOARD_READ,
            PermissionCode.PROFILE_READ_OWN,
            PermissionCode.PROFILE_UPDATE_OWN,
            PermissionCode.EMPLOYEES_READ_TEAM,
            PermissionCode.EMPLOYEES_READ_ALL,
            PermissionCode.EMPLOYEES_WRITE,
            PermissionCode.INVITATIONS_MANAGE,
            PermissionCode.ROLES_READ,
            PermissionCode.SETTINGS_READ,
            PermissionCode.ATTENDANCE_OWN,
            PermissionCode.ATTENDANCE_READ_TEAM,
            PermissionCode.ATTENDANCE_READ_ALL,
            PermissionCode.ATTENDANCE_ADJUST_APPROVE,
            PermissionCode.LEAVE_OWN,
            PermissionCode.LEAVE_APPROVE_HR,
            PermissionCode.PAYSLIPS_READ_OWN,
            PermissionCode.PAYROLL_ADMINISTER,
            PermissionCode.TASKS_PARTICIPATE,
            PermissionCode.TASKS_MANAGE,
            PermissionCode.PROJECTS_PARTICIPATE,
            PermissionCode.PROJECTS_MANAGE,
            PermissionCode.ANNOUNCEMENTS_READ,
            PermissionCode.ANNOUNCEMENTS_MANAGE,
            PermissionCode.DOCUMENTS_READ_AUTHORIZED,
            PermissionCode.DOCUMENTS_UPLOAD_PERSONAL,
            PermissionCode.DOCUMENTS_MANAGE_ALL,
            PermissionCode.PERFORMANCE_OWN,
            PermissionCode.PERFORMANCE_MANAGE_CYCLES,
            PermissionCode.NOTIFICATIONS_OWN,
        }
    ),
    RoleCode.SUPER_ADMIN: frozenset(PermissionCode),
}
