"""Alembic migration environment."""

from __future__ import annotations

from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context
from app.core.config import get_settings
from app.core.db import Base
from app.modules.ai import models as ai_models  # noqa: F401
from app.modules.audit import models as audit_models  # noqa: F401
from app.modules.auth import models as auth_models  # noqa: F401
from app.modules.checks import models as check_models  # noqa: F401
from app.modules.comparisons import models as comparison_models  # noqa: F401
from app.modules.deployments import models as deployment_models  # noqa: F401
from app.modules.error_events import models as error_event_models  # noqa: F401
from app.modules.github import models as github_models  # noqa: F401
from app.modules.incidents import models as incident_models  # noqa: F401
from app.modules.monitors import models as monitor_models  # noqa: F401
from app.modules.notifications import models as notification_models  # noqa: F401
from app.modules.organizations import models as org_models  # noqa: F401
from app.modules.projects import models as project_models  # noqa: F401
from app.modules.reports import models as report_models  # noqa: F401
from app.modules.suggestions import models as suggestion_models  # noqa: F401
from app.modules.users import models as user_models  # noqa: F401

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_url() -> str:
    return get_settings().database_url


def run_migrations_offline() -> None:
    url = get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _include_name(name: str | None, type_: str, _parent_names: dict[str, str | None]) -> bool:
    return not (type_ == "table" and name is not None and name.startswith("check_results_p"))


def run_migrations_online() -> None:
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = get_url()
    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            include_name=_include_name,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
