"""Request/response models for the management API. Requests forbid unknown fields, so immutable fields
(group code, equipment code, report-type code, ...) cannot be sent at all — they fail with 422."""
from datetime import datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from app.core.password_policy import MAX_PASSWORD_LENGTH

T = TypeVar("T")

Mode = Literal["REQUIRED", "OPTIONAL", "NONE"]  # labor and equipment share one rule set

MAX_OFFSET = 100_000  # deep OFFSETs make PostgreSQL walk that many rows; use keyset pagination if data ever outgrows this


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


# ---- users
class UserOut(BaseModel):
    id: int
    username: str | None  # None = a person without a login profile
    full_name: str
    first_name: str | None
    last_name: str | None
    personnel_code: int | None
    mobile: str | None  # only for callers holding personnel.mobile.view, else None
    role_code: str | None
    role_label_fa: str | None
    has_login: bool
    login_enabled: bool
    is_active: bool
    must_change_password: bool
    group_ids: list[int]
    needs_group: bool  # active person with no group who is not organisation-wide (MANAGEMENT/AUDITOR)
    created_at: datetime
    updated_at: datetime


class UserCreate(Request):
    username: str = Field(min_length=1, max_length=64)
    full_name: str = Field(min_length=1, max_length=128)
    role_code: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    group_ids: list[int] = Field(default_factory=list, max_length=200)
    must_change_password: bool = True


class UserUpdate(Request):
    full_name: str | None = Field(default=None, max_length=128)
    first_name: str | None = Field(default=None, max_length=64)
    last_name: str | None = Field(default=None, max_length=64)
    role_code: str | None = Field(default=None, max_length=32)


CodeReason = Literal["TYPO", "UNIT_CHANGE", "REHIRE", "ORG_WIDE_CHANGE", "OTHER"]
UsernameReason = Literal["TYPO", "NAME_CHANGE", "OTHER"]


class ProfileCreate(Request):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    role_code: str = Field(min_length=1, max_length=32)  # USER or EXPERT (checked by the service)
    must_change_password: bool = True


class PersonCreate(Request):
    """A new person: all four identity fields are mandatory; `profile` (optional) also creates the login profile."""
    first_name: str = Field(min_length=1, max_length=64)
    last_name: str = Field(min_length=1, max_length=64)
    personnel_code: str = Field(min_length=1, max_length=8)
    mobile: str = Field(min_length=1, max_length=32)
    group_ids: list[int] = Field(default_factory=list, max_length=200)
    profile: ProfileCreate | None = None


class PersonnelCodeSet(Request):
    personnel_code: str = Field(min_length=1, max_length=8)
    reason: CodeReason | None = None  # required when an existing code is CHANGED
    note: str | None = Field(default=None, max_length=200)  # same limit as the service; required with reason OTHER


class MobileSet(Request):
    mobile: str = Field(min_length=1, max_length=32)


class UsernameSet(Request):
    username: str = Field(min_length=1, max_length=64)
    reason: UsernameReason
    note: str | None = Field(default=None, max_length=200)  # same limit as the service


class NoGroupAlertOut(BaseModel):
    count: int
    show: bool


class UserGroupsSet(Request):
    group_ids: list[int] = Field(max_length=200)


class PasswordReset(Request):
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    must_change_password: bool = True


class CountOut(BaseModel):
    users_affected: int


# ---- groups
class GroupOut(BaseModel):
    id: int
    code: str
    name: str
    description: str | None
    is_active: bool
    equipment_count: int
    member_count: int
    created_at: datetime
    updated_at: datetime


class GroupCreate(Request):
    code: str = Field(min_length=1, max_length=16)
    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2000)


class GroupUpdate(Request):
    name: str | None = Field(default=None, max_length=128)
    description: str | None = Field(default=None, max_length=2000)


# ---- equipment
class EquipmentOut(BaseModel):
    id: int
    equipment_code: str
    group_id: int
    group_code: str
    group_name: str
    description: str | None
    is_active: bool
    is_stopped: bool = False  # a failure episode is open now
    created_at: datetime
    updated_at: datetime


class EquipmentCreate(Request):
    equipment_code: str = Field(min_length=1, max_length=64)
    group_id: int
    description: str | None = Field(default=None, max_length=2000)


class EquipmentUpdate(Request):
    description: str | None = Field(default=None, max_length=2000)


class EquipmentMove(Request):
    group_id: int


# ---- report types
class ReportTypeOut(BaseModel):
    id: int
    code: str
    name_fa: str
    is_failure: bool
    labor_mode: Mode
    equipment_mode: Mode
    help_fa: str | None
    is_system: bool = False  # built-in kind: cannot be deactivated or deleted; only help_fa is editable
    kind: str | None = None
    followup_mode: Mode = "NONE"
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ReportTypeCreate(Request):
    code: str = Field(min_length=1, max_length=32)
    name_fa: str = Field(min_length=1, max_length=128)
    is_failure: bool = False
    labor_mode: Mode = "REQUIRED"
    equipment_mode: Mode = "REQUIRED"
    help_fa: str | None = Field(default=None, max_length=300)


class ReportTypeUpdate(Request):
    name_fa: str | None = Field(default=None, max_length=128)
    is_failure: bool | None = None
    labor_mode: Mode | None = None
    equipment_mode: Mode | None = None
    help_fa: str | None = Field(default=None, max_length=300)  # explicit null clears it


# ---- failure-type / restore-action lists (redesign-lists)
class ListItemOut(BaseModel):
    id: int
    group_id: int | None  # null = usable in every group
    name: str
    is_active: bool
    usage_count: int | None = None  # managers only
    created_at: datetime
    updated_at: datetime


class ListItemCreate(Request):
    name: str = Field(min_length=1, max_length=100)  # the real limit (50 after trimming) is enforced by the service
    group_id: int | None = None


class ListItemRename(Request):
    name: str = Field(min_length=1, max_length=100)


# ---- settings
class SettingOut(BaseModel):
    key: str
    label_fa: str
    description: str
    value: int
    default: int
    minimum: int
    maximum: int
    special_values: list[int]
    is_default: bool
    updated_at: datetime | None
    updated_by: int | None


class SettingUpdate(Request):
    value: int


# ---- dashboard / lookups
class GroupSummary(BaseModel):
    id: int
    code: str
    name: str
    active_equipment: int
    active_members: int


class DashboardOut(BaseModel):
    active_users: int
    inactive_users: int
    active_equipment: int
    inactive_equipment: int
    active_groups: int
    groups: list[GroupSummary]


class RoleOut(BaseModel):
    code: str
    label_fa: str
