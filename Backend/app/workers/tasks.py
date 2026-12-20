"""Central task registry imported by Celery for autodiscovery."""

from __future__ import annotations

from app.modules.ai import tasks as ai_tasks  # noqa: F401
from app.modules.auth import tasks as auth_tasks  # noqa: F401
from app.modules.checks import tasks as checks_tasks  # noqa: F401
from app.modules.comparisons import tasks as comparisons_tasks  # noqa: F401
from app.modules.deployments import tasks as deployments_tasks  # noqa: F401
from app.modules.github import tasks as github_tasks  # noqa: F401
from app.modules.notifications import tasks as notifications_tasks  # noqa: F401
from app.modules.organizations import tasks as org_tasks  # noqa: F401
from app.modules.reports import tasks as reports_tasks  # noqa: F401
from app.modules.suggestions import tasks as suggestions_tasks  # noqa: F401
from app.modules.user_flows import tasks as user_flows_tasks  # noqa: F401
from app.workers import maintenance  # noqa: F401
