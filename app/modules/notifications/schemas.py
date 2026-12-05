import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificationOut(BaseModel):
    id: uuid.UUID
    title: str
    body: str
    type: str
    route_destination: str
    read_at: datetime | None = None
    created_at: datetime


class UnreadCountOut(BaseModel):
    unread_count: int


class ReadAllOut(BaseModel):
    updated_count: int


class NotificationPreferencesSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attendance_alerts: bool = True
    leave_updates: bool = True
    task_updates: bool = True
    payroll_notifications: bool = True
    announcement_notifications: bool = True
    performance_notifications: bool = True
