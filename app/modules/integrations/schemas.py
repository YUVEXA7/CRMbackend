from pydantic import BaseModel, Field


class WorkspaceStatusOut(BaseModel):
    domain: str
    sso_client_id: str
    sso_configured: bool
    service_account_configured: bool
    calendar_configured: bool
    drive_configured: bool
    admin_email: str | None = None
    calendar_id: str
    drive_folder_id: str | None = None
    required_scopes: list[str] = Field(default_factory=list)


class DirectorySyncedUserOut(BaseModel):
    employee_code: str
    full_name: str
    work_email: str
    department: str
    designation: str
    status: str
    action: str


class DirectorySyncResultOut(BaseModel):
    domain: str
    total_workspace_users: int
    created: int
    updated: int
    suspended: int
    skipped: int
    users: list[DirectorySyncedUserOut] = Field(default_factory=list)


class CalendarSyncResultOut(BaseModel):
    calendar_id: str
    year: int
    holidays_synced: int
    leaves_synced: int
    created: int
    updated: int


class DriveFileOut(BaseModel):
    id: str
    name: str
    mime_type: str
    web_view_link: str | None = None
    modified_time: str | None = None
