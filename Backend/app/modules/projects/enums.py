"""Project and deploy token enums."""

from __future__ import annotations

from enum import StrEnum


class DeploymentSourceMode(StrEnum):
    """Configured deployment source for a project (persisted in Phase 5)."""

    GITHUB_DEPLOYMENTS = "github_deployments"
    WORKFLOW_RUNS = "workflow_runs"
    PUSH_TO_BRANCH = "push_to_branch"
    API_ONLY = "api_only"
