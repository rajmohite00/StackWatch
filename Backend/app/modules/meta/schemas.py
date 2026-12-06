"""Pydantic schemas for health and meta endpoints."""

from __future__ import annotations

from pydantic import BaseModel


class HealthLiveRead(BaseModel):
    status: str


class HealthReadyChecks(BaseModel):
    database: str
    redis: str
    migrations: str


class HealthReadyRead(BaseModel):
    status: str
    checks: HealthReadyChecks


class FeatureFlagsRead(BaseModel):
    ai: bool
    github: bool
    code_suggestions: bool


class LimitsRead(BaseModel):
    organizations_per_user: int
    members_per_organization: int
    projects_per_organization: int
    monitors_per_organization: int
    min_check_interval_seconds: int
    notification_channels_per_organization: int
    ai_analyses_per_day: int
    code_suggestions_per_day: int
    reports_per_day: int


class MetaRead(BaseModel):
    app_name: str
    version: str
    features: FeatureFlagsRead
    limits: LimitsRead
