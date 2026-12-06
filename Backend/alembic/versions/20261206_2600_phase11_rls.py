"""Phase 11.2 PostgreSQL Row-Level Security policies and least-privilege role.

Revision ID: 20261206_2600_phase11_rls
Revises: 20261206_2500_phase11_2fa
Create Date: 20261206 26:00:00.000000+00:00
"""

from __future__ import annotations

from alembic import op

revision = "20261206_2600_phase11_rls"
down_revision = "20261206_2500_phase11_2fa"
branch_labels = None
depends_on = None

# Tenant tables keyed directly by organization_id (excluding memberships & audit_logs,
# which use tailored policies).
ORG_SCOPED_TABLES: tuple[str, ...] = (
    "ai_analyses",
    "check_results",
    "check_rollups_hourly",
    "code_access_grants",
    "code_suggestions",
    "deployment_comparisons",
    "deployments",
    "github_installations",
    "incidents",
    "invitations",
    "monitors",
    "notification_channels",
    "notification_deliveries",
    "project_deploy_tokens",
    "projects",
    "pull_request_proposals",
    "reports",
    "repositories",
    "ssl_checks",
)


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'stackwatch_app') THEN
                CREATE ROLE stackwatch_app
                    NOLOGIN NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE;
            ELSE
                ALTER ROLE stackwatch_app
                    WITH NOLOGIN NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE;
            END IF;
        END
        $$;
        """
    )
    op.execute("GRANT stackwatch_app TO CURRENT_USER;")
    op.execute("GRANT USAGE ON SCHEMA public TO stackwatch_app;")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO stackwatch_app;"
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO stackwatch_app;")
    op.execute("REVOKE UPDATE, DELETE ON public.audit_logs FROM stackwatch_app;")

    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.app_has_org_access(target_org_id uuid)
        RETURNS boolean
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = public
        AS $$
        DECLARE
            v_bypass text := current_setting('app.rls_bypass', true);
            v_org_text text := nullif(current_setting('app.current_org_id', true), '');
            v_user_text text := nullif(current_setting('app.current_user_id', true), '');
            v_org_id uuid;
            v_user_id uuid;
        BEGIN
            IF v_bypass = 'on' THEN
                RETURN true;
            END IF;

            IF target_org_id IS NULL THEN
                RETURN false;
            END IF;

            IF v_org_text IS NOT NULL THEN
                v_org_id := v_org_text::uuid;
                IF target_org_id <> v_org_id THEN
                    RETURN false;
                END IF;
                IF v_user_text IS NOT NULL THEN
                    v_user_id := v_user_text::uuid;
                    RETURN EXISTS (
                        SELECT 1
                        FROM public.memberships m
                        WHERE m.organization_id = v_org_id
                          AND m.user_id = v_user_id
                    );
                END IF;
                RETURN true;
            END IF;

            IF v_user_text IS NOT NULL THEN
                v_user_id := v_user_text::uuid;
                RETURN EXISTS (
                    SELECT 1
                    FROM public.memberships m
                    WHERE m.organization_id = target_org_id
                      AND m.user_id = v_user_id
                );
            END IF;

            RETURN false;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.app_can_read_org(
            target_org_id uuid,
            creator_user_id uuid
        )
        RETURNS boolean
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = public
        AS $$
        DECLARE
            v_org_text text := nullif(current_setting('app.current_org_id', true), '');
            v_user_text text := nullif(current_setting('app.current_user_id', true), '');
        BEGIN
            IF public.app_has_org_access(target_org_id) THEN
                RETURN true;
            END IF;

            IF v_org_text IS NULL
               AND v_user_text IS NOT NULL
               AND creator_user_id IS NOT NULL
               AND creator_user_id = v_user_text::uuid
               AND NOT EXISTS (
                   SELECT 1
                   FROM public.memberships m
                   WHERE m.organization_id = target_org_id
               ) THEN
                RETURN true;
            END IF;

            RETURN false;
        END;
        $$;
        """
    )

    op.execute("GRANT EXECUTE ON FUNCTION public.app_has_org_access(uuid) TO PUBLIC;")
    op.execute("GRANT EXECUTE ON FUNCTION public.app_can_read_org(uuid, uuid) TO PUBLIC;")

    # organizations
    op.execute("ALTER TABLE public.organizations ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY organizations_select_policy ON public.organizations
        FOR SELECT
        USING (public.app_can_read_org(id, created_by_user_id));
        """
    )
    op.execute(
        """
        CREATE POLICY organizations_insert_policy ON public.organizations
        FOR INSERT
        WITH CHECK (
            current_setting('app.rls_bypass', true) = 'on'
            OR (
                nullif(current_setting('app.current_user_id', true), '') IS NOT NULL
                AND (
                    created_by_user_id IS NULL
                    OR created_by_user_id = nullif(current_setting('app.current_user_id', true), '')::uuid
                )
            )
            OR nullif(current_setting('app.current_org_id', true), '')::uuid = id
        );
        """
    )
    op.execute(
        """
        CREATE POLICY organizations_update_policy ON public.organizations
        FOR UPDATE
        USING (public.app_has_org_access(id))
        WITH CHECK (public.app_has_org_access(id));
        """
    )
    op.execute(
        """
        CREATE POLICY organizations_delete_policy ON public.organizations
        FOR DELETE
        USING (public.app_has_org_access(id));
        """
    )

    # memberships (direct non-recursive predicate)
    op.execute("ALTER TABLE public.memberships ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY memberships_tenant_isolation ON public.memberships
        FOR ALL
        USING (
            current_setting('app.rls_bypass', true) = 'on'
            OR organization_id = nullif(current_setting('app.current_org_id', true), '')::uuid
            OR (
                nullif(current_setting('app.current_org_id', true), '') IS NULL
                AND user_id = nullif(current_setting('app.current_user_id', true), '')::uuid
            )
        )
        WITH CHECK (
            current_setting('app.rls_bypass', true) = 'on'
            OR organization_id = nullif(current_setting('app.current_org_id', true), '')::uuid
            OR (
                nullif(current_setting('app.current_org_id', true), '') IS NULL
                AND user_id = nullif(current_setting('app.current_user_id', true), '')::uuid
            )
        );
        """
    )

    # Standard organization_id tenant tables
    for table_name in ORG_SCOPED_TABLES:
        op.execute(f"ALTER TABLE public.{table_name} ENABLE ROW LEVEL SECURITY;")
        op.execute(
            f"""
            CREATE POLICY {table_name}_tenant_isolation ON public.{table_name}
            FOR ALL
            USING (public.app_has_org_access(organization_id))
            WITH CHECK (public.app_has_org_access(organization_id));
            """
        )

    # Child tables without direct organization_id
    op.execute("ALTER TABLE public.incident_events ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY incident_events_tenant_isolation ON public.incident_events
        FOR ALL
        USING (
            current_setting('app.rls_bypass', true) = 'on'
            OR EXISTS (
                SELECT 1
                FROM public.incidents i
                WHERE i.id = incident_events.incident_id
                  AND public.app_has_org_access(i.organization_id)
            )
        )
        WITH CHECK (
            current_setting('app.rls_bypass', true) = 'on'
            OR EXISTS (
                SELECT 1
                FROM public.incidents i
                WHERE i.id = incident_events.incident_id
                  AND public.app_has_org_access(i.organization_id)
            )
        );
        """
    )

    op.execute("ALTER TABLE public.ai_feedback ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY ai_feedback_tenant_isolation ON public.ai_feedback
        FOR ALL
        USING (
            current_setting('app.rls_bypass', true) = 'on'
            OR EXISTS (
                SELECT 1
                FROM public.ai_analyses a
                WHERE a.id = ai_feedback.analysis_id
                  AND public.app_has_org_access(a.organization_id)
            )
        )
        WITH CHECK (
            current_setting('app.rls_bypass', true) = 'on'
            OR EXISTS (
                SELECT 1
                FROM public.ai_analyses a
                WHERE a.id = ai_feedback.analysis_id
                  AND public.app_has_org_access(a.organization_id)
            )
        );
        """
    )

    # Append-only audit_logs with nullable organization_id
    op.execute("ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY audit_logs_select_policy ON public.audit_logs
        FOR SELECT
        USING (
            current_setting('app.rls_bypass', true) = 'on'
            OR (
                organization_id IS NOT NULL
                AND public.app_has_org_access(organization_id)
            )
            OR (
                organization_id IS NULL
                AND nullif(current_setting('app.current_org_id', true), '') IS NULL
                AND actor_user_id = nullif(current_setting('app.current_user_id', true), '')::uuid
            )
        );
        """
    )
    op.execute(
        """
        CREATE POLICY audit_logs_insert_policy ON public.audit_logs
        FOR INSERT
        WITH CHECK (
            current_setting('app.rls_bypass', true) = 'on'
            OR (
                organization_id IS NOT NULL
                AND public.app_has_org_access(organization_id)
            )
            OR (
                organization_id IS NULL
                AND (
                    actor_user_id IS NULL
                    OR actor_user_id = nullif(current_setting('app.current_user_id', true), '')::uuid
                )
            )
        );
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS audit_logs_insert_policy ON public.audit_logs;")
    op.execute("DROP POLICY IF EXISTS audit_logs_select_policy ON public.audit_logs;")
    op.execute("ALTER TABLE public.audit_logs DISABLE ROW LEVEL SECURITY;")

    op.execute("DROP POLICY IF EXISTS ai_feedback_tenant_isolation ON public.ai_feedback;")
    op.execute("ALTER TABLE public.ai_feedback DISABLE ROW LEVEL SECURITY;")

    op.execute("DROP POLICY IF EXISTS incident_events_tenant_isolation ON public.incident_events;")
    op.execute("ALTER TABLE public.incident_events DISABLE ROW LEVEL SECURITY;")

    for table_name in ORG_SCOPED_TABLES:
        op.execute(f"DROP POLICY IF EXISTS {table_name}_tenant_isolation ON public.{table_name};")
        op.execute(f"ALTER TABLE public.{table_name} DISABLE ROW LEVEL SECURITY;")

    op.execute("DROP POLICY IF EXISTS memberships_tenant_isolation ON public.memberships;")
    op.execute("ALTER TABLE public.memberships DISABLE ROW LEVEL SECURITY;")

    op.execute("DROP POLICY IF EXISTS organizations_delete_policy ON public.organizations;")
    op.execute("DROP POLICY IF EXISTS organizations_update_policy ON public.organizations;")
    op.execute("DROP POLICY IF EXISTS organizations_insert_policy ON public.organizations;")
    op.execute("DROP POLICY IF EXISTS organizations_select_policy ON public.organizations;")
    op.execute("ALTER TABLE public.organizations DISABLE ROW LEVEL SECURITY;")

    op.execute("DROP FUNCTION IF EXISTS public.app_can_read_org(uuid, uuid);")
    op.execute("DROP FUNCTION IF EXISTS public.app_has_org_access(uuid);")

    op.execute("REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM stackwatch_app;")
    op.execute("REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM stackwatch_app;")
    op.execute("REVOKE USAGE ON SCHEMA public FROM stackwatch_app;")
