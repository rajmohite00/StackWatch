"""Deployment tracking enums."""

from __future__ import annotations

from enum import StrEnum


class DeploymentSource(StrEnum):
    """Origin mechanism of a recorded deployment."""

    GITHUB_DEPLOYMENT = "github_deployment"
    WORKFLOW_RUN = "workflow_run"
    PUSH = "push"
    API = "api"


class DeploymentStatus(StrEnum):
    """Execution lifecycle state of a deployment."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    SUCCESS = "success"
    FAILURE = "failure"
    ERROR = "error"
    INACTIVE = "inactive"
