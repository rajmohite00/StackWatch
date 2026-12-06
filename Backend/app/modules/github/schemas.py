"""Pydantic schemas for GitHub App installation, repositories, and webhooks."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.github.enums import CodeAccessScope, GithubAppKind
from app.modules.projects.enums import DeploymentSourceMode


class GithubInstallUrlRead(BaseModel):
    """Signed GitHub App installation URL."""

    url: str


class GithubInstallationRead(BaseModel):
    """Linked GitHub App installation summary."""

    id: UUID
    organization_id: UUID
    app_kind: GithubAppKind
    github_installation_id: int
    account_login: str
    account_type: str
    repository_selection: str
    suspended_at: datetime | None = None
    removed_at: datetime | None = None
    repository_count: int = 0
    created_at: datetime


class RepositoryRead(BaseModel):
    """Repository synchronized under an organization."""

    id: UUID
    github_repo_id: int
    full_name: str
    default_branch: str
    is_private: bool
    html_url: str
    is_archived: bool
    covered_by: list[GithubAppKind]


class ConnectRepositoryRequest(BaseModel):
    """Payload for PUT /projects/{project_id}/repository."""

    repository_id: UUID
    deployment_source: DeploymentSourceMode
    deployment_branch: str | None = Field(default=None, max_length=255)
    deployment_workflow_name: str | None = Field(default=None, max_length=255)


class QueuedSyncRead(BaseModel):
    """Response confirming an installation sync job was enqueued."""

    queued: bool = True


class WebhookAcceptedRead(BaseModel):
    """Response confirming webhook delivery acceptance."""

    accepted: bool = True
    duplicate: bool = False


class CodeAccessGrantRequest(BaseModel):
    """Payload for PUT /projects/{project_id}/code-access."""

    scope: CodeAccessScope
    acknowledge: bool


class CodeAccessGrantRead(BaseModel):
    """Active or updated project code access authorization."""

    id: UUID
    organization_id: UUID
    project_id: UUID
    repository_id: UUID
    scope: CodeAccessScope
    granted_by_user_id: UUID | None = None
    granted_at: datetime
    revoked_at: datetime | None = None
