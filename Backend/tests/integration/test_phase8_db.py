"""PostgreSQL-backed integration and API tests for Phase 8 (Code Access & code suggestions)."""

from __future__ import annotations

import base64
import json
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
import respx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ForbiddenError, RateLimitedError, ValidationFailedError
from app.core.time import utcnow
from app.modules.ai import service as ai_service
from app.modules.ai.enums import AnalysisTrigger, Confidence, JobStatus
from app.modules.ai.evidence import build_evidence_bundle
from app.modules.ai.models import AiAnalysis
from app.modules.ai.providers.fake import FakeLLMProvider
from app.modules.audit.models import AuditLog
from app.modules.deployments.models import Deployment
from app.modules.github import service as github_service
from app.modules.github.enums import CodeAccessScope, GithubAppKind
from app.modules.github.models import CodeAccessGrant, GithubInstallation, Repository
from app.modules.github.schemas import CodeAccessGrantRequest
from app.modules.incidents import service as incidents_service
from app.modules.incidents.enums import IncidentSeverity, IncidentType
from app.modules.incidents.models import IncidentEvent
from app.modules.projects import service as projects_service
from app.modules.projects.enums import DeploymentSourceMode
from app.modules.suggestions import queries as suggestion_queries
from app.modules.suggestions import service as suggestions_service
from app.modules.suggestions.enums import SuggestionStatus
from tests.conftest import FakeRedis
from tests.factories import make_deployment, make_monitor, make_org, make_project, make_user


def _make_rsa_keypair_file(tmp_path: Path) -> Path:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    key_file = tmp_path / "code_app.pem"
    key_file.write_bytes(pem)
    return key_file


def _attach_code_repo(
    db: Session,
    *,
    org_id: object,
    project: object,
    gh_inst_id: int = 888001,
) -> tuple[GithubInstallation, Repository]:
    inst = GithubInstallation(
        organization_id=org_id,
        app_kind=GithubAppKind.CODE_ACCESS,
        github_installation_id=gh_inst_id,
        account_login="acme",
        account_type="Organization",
        account_github_id=9001,
        repository_selection="selected",
        permissions={"metadata": "read", "contents": "write", "pull_requests": "write"},
    )
    db.add(inst)
    db.flush()

    repo = Repository(
        organization_id=org_id,
        github_repo_id=555001,
        full_name="acme/checkout-api",
        default_branch="main",
        is_private=True,
        html_url="https://github.com/acme/checkout-api",
        code_installation_id=inst.id,
    )
    db.add(repo)
    db.flush()
    project.repository_id = repo.id  # type: ignore[attr-defined]
    db.flush()
    return inst, repo


@pytest.mark.db
@respx.mock
def test_ac_05_1_no_grant_makes_zero_github_calls_and_grant_enables_source_evidence(
    db_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pem_path = _make_rsa_keypair_file(tmp_path)
    monkeypatch.setenv("GITHUB_CODE_APP_ID", "77123")
    monkeypatch.setenv("GITHUB_CODE_APP_PRIVATE_KEY_PATH", str(pem_path))
    monkeypatch.setenv("GITHUB_API_BASE_URL", "https://api.github.test")
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    from app.core.config import get_settings
    from app.modules.github.client import _load_private_key

    _load_private_key.cache_clear()
    get_settings.cache_clear()

    owner = make_user(db_session, email="ac05-owner@example.com")
    org = make_org(db_session, owner=owner)
    project = make_project(db_session, org=org)
    monitor = make_monitor(db_session, project=project, url="https://shop.example.com/checkout")
    inst, repo = _attach_code_repo(db_session, org_id=org.id, project=project, gh_inst_id=888111)

    now = utcnow()
    prev_dep = make_deployment(db_session, project=project)
    prev_dep.commit_sha = "1" * 40
    prev_dep.started_at = now - timedelta(hours=2)
    prev_dep.finished_at = now - timedelta(hours=2)

    bad_dep = make_deployment(db_session, project=project)
    bad_dep.commit_sha = "2" * 40
    bad_dep.started_at = now - timedelta(minutes=15)
    bad_dep.finished_at = now - timedelta(minutes=14)
    db_session.flush()

    inc, _ = incidents_service.open_or_update(
        db_session,
        organization_id=org.id,
        project_id=project.id,
        monitor_id=monitor.id,
        deployment_id=bad_dep.id,
        incident_type=IncidentType.MONITOR_DOWN,
        severity=IncidentSeverity.CRITICAL,
        title="Checkout 502 error",
        summary="Checkout handler timing out",
        dedup_key=f"monitor:{monitor.id}:down",
        monitor_name=monitor.name,
    )

    # Register strict respx routes for Contents/Compare — assert ZERO calls before grant!
    tok_route = respx.post("https://api.github.test/app/installations/888111/access_tokens").mock(
        return_value=httpx.Response(201, json={"token": "ghs_narrowed_read_tok"})
    )
    cmp_route = respx.get(
        f"https://api.github.test/repos/acme/checkout-api/compare/{'1' * 40}...{'2' * 40}"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "files": [
                    {
                        "filename": ".env.production",
                        "status": "modified",
                        "additions": 10,
                        "deletions": 0,
                        "patch": "@@ -1,1 +1,2 @@\n+SECRET=abc",
                    },
                    {
                        "filename": ".github/workflows/deploy.yml",
                        "status": "modified",
                        "additions": 5,
                        "deletions": 1,
                        "patch": "@@ -1,1 +1,1 @@\n+run: echo hi",
                    },
                    {
                        "filename": "src/checkout.py",
                        "status": "modified",
                        "additions": 2,
                        "deletions": 1,
                        "patch": "@@ -1,3 +1,3 @@\n-    timeout_ms = 200\n+    timeout_ms = 50",
                    },
                ]
            },
        )
    )
    env_route = respx.get(
        f"https://api.github.test/repos/acme/checkout-api/contents/.env.production?ref={'2' * 40}"
    ).mock(return_value=httpx.Response(200, json={}))
    py_content = (
        "def checkout():\n"
        "    api_secret = 'ghp_1234567890123456789012345'\n"
        "    timeout_ms = 200\n"
        "    return timeout_ms\n"
    )
    src_route = respx.get(
        f"https://api.github.test/repos/acme/checkout-api/contents/src/checkout.py?ref={'2' * 40}"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "type": "file",
                "sha": "f" * 40,
                "size": len(py_content.encode()),
                "content": base64.b64encode(py_content.encode()).decode(),
            },
        )
    )

    redis = FakeRedis()

    # 1. Without a grant, use_source_code fails 403 and evidence makes 0 GitHub calls.
    with pytest.raises(ForbiddenError) as exc_nogrant:
        ai_service.request_analysis(db_session, incident=inc, user=owner, use_source_code=True)
    assert exc_nogrant.value.code == "code_access_required"

    bundle_no_grant = build_evidence_bundle(
        db_session,
        incident_id=inc.id,
        use_source_code=True,
        redis_client=redis,  # type: ignore[arg-type]
    )
    assert tok_route.call_count == 0
    assert cmp_route.call_count == 0
    assert src_route.call_count == 0
    assert env_route.call_count == 0
    assert all(i.kind != "source_file" for i in bundle_no_grant.items)

    # 2. Grant without acknowledge=True fails 422
    with pytest.raises(ValidationFailedError):
        github_service.grant_project_code_access(
            db_session,
            project=project,
            actor=owner,
            data=CodeAccessGrantRequest(scope=CodeAccessScope.READ, acknowledge=False),
            redis_client=redis,  # type: ignore[arg-type]
        )

    # 3. Grant with acknowledge=True succeeds and populates ProjectRead.code_access
    grant = github_service.grant_project_code_access(
        db_session,
        project=project,
        actor=owner,
        data=CodeAccessGrantRequest(scope=CodeAccessScope.READ, acknowledge=True),
        redis_client=redis,  # type: ignore[arg-type]
    )
    assert grant.scope == CodeAccessScope.READ
    proj_read = projects_service.to_project_read(project, db=db_session)
    assert proj_read.code_access is not None
    assert proj_read.code_access["scope"] == "read"

    # 4. With grant, source evidence collects diff/source redacted and skips .env/workflows.
    bundle = build_evidence_bundle(
        db_session,
        incident_id=inc.id,
        use_source_code=True,
        redis_client=redis,  # type: ignore[arg-type]
    )
    kinds = [item.kind for item in bundle.items]
    assert "diff_summary" in kinds
    assert "diff_patch" in kinds
    assert "source_file" in kinds
    assert tok_route.call_count == 1
    assert cmp_route.call_count == 1
    assert src_route.call_count == 1
    assert env_route.call_count == 0  # Forbidden path NEVER requested from GitHub!

    tok_req_body = json.loads(tok_route.calls[0].request.content.decode())
    assert tok_req_body["repositories"] == ["checkout-api"]
    assert tok_req_body["permissions"] == {"contents": "read"}

    src_item = next(item for item in bundle.items if item.kind == "source_file")
    assert src_item.data["path"] == "src/checkout.py"
    assert "ghp_" not in src_item.data["excerpt"]
    assert any(k.startswith("gh:inst_tok:code_access:888111:") for k in redis._kv)

    # 5. AC-05.2 Revocation immediately purges cached read tokens & schedules excerpt cleanup
    a = ai_service.request_analysis(db_session, incident=inc, user=owner, use_source_code=True)
    assert a is not None
    ai_service.run_analysis(
        db_session,
        analysis_id=a.id,
        provider_override=FakeLLMProvider(),
        redis_client=redis,  # type: ignore[arg-type]
    )
    github_service.revoke_project_code_access(
        db_session,
        project=project,
        actor=owner,
        redis_client=redis,  # type: ignore[arg-type]
    )
    assert not any(k.startswith("gh:inst_tok:code_access:888111:") for k in redis._kv)
    purged = github_service.purge_revoked_source_excerpts(db_session, project_id=project.id)
    assert purged == 1
    db_session.expire_all()
    refreshed_a = db_session.get(AiAnalysis, a.id)
    assert refreshed_a is not None
    purged_src = next(i for i in (refreshed_a.evidence or []) if i["kind"] == "source_file")
    assert purged_src["data"]["reason"] == "[expired]"

    actions = list(
        db_session.scalars(select(AuditLog.action).where(AuditLog.organization_id == org.id)).all()
    )
    assert "code_access.granted" in actions
    assert "code_access.revoked" in actions
    get_settings.cache_clear()


@pytest.mark.db
@respx.mock
def test_ac_18_1_code_suggestion_generation_rejection_limits_and_push_webhook(
    db_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pem_path = _make_rsa_keypair_file(tmp_path)
    monkeypatch.setenv("GITHUB_CODE_APP_ID", "77124")
    monkeypatch.setenv("GITHUB_CODE_APP_PRIVATE_KEY_PATH", str(pem_path))
    monkeypatch.setenv("GITHUB_API_BASE_URL", "https://api.github.test")
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("AI_DAILY_SUGGESTION_LIMIT_PER_ORG", "2")
    from app.core.config import get_settings
    from app.modules.github.client import _load_private_key

    _load_private_key.cache_clear()
    get_settings.cache_clear()

    owner = make_user(db_session, email="sug-owner@example.com")
    outsider = make_user(db_session, email="sug-outsider@example.com")
    org = make_org(db_session, owner=owner)
    project = make_project(db_session, org=org)
    project.deployment_source = DeploymentSourceMode.PUSH_TO_BRANCH
    project.deployment_branch = "main"
    monitor = make_monitor(db_session, project=project)
    _inst, repo = _attach_code_repo(db_session, org_id=org.id, project=project, gh_inst_id=777002)

    # push_main.json webhook payload creates inferred push deployment via Code Access App.
    fixture_path = Path(__file__).resolve().parents[1] / "fixtures" / "github" / "push_main.json"
    push_payload = json.loads(fixture_path.read_text(encoding="utf-8"))
    push_payload["repository"]["id"] = repo.github_repo_id
    from app.modules.deployments import service as deployments_service
    from app.modules.github.enums import WebhookDeliveryStatus
    from app.modules.github.models import GithubWebhookDelivery

    delivery = GithubWebhookDelivery(
        delivery_id=f"deliv-{uuid4()}",
        app_kind=GithubAppKind.CODE_ACCESS,
        event="push",
        action=None,
        github_installation_id=777002,
        payload=push_payload,
        status=WebhookDeliveryStatus.RECEIVED,
    )
    db_session.add(delivery)
    db_session.flush()
    assert (
        deployments_service.process_webhook_deployment_event(db_session, delivery.delivery_id)
        == "processed"
    )
    dep = db_session.scalar(select(Deployment).where(Deployment.project_id == project.id))
    assert dep is not None
    assert dep.source.value == "push"

    inc, _ = incidents_service.open_or_update(
        db_session,
        organization_id=org.id,
        project_id=project.id,
        monitor_id=monitor.id,
        deployment_id=dep.id,
        incident_type=IncidentType.MONITOR_DOWN,
        severity=IncidentSeverity.CRITICAL,
        title="Checkout timeout",
        summary="200ms threshold too low",
        dedup_key=f"monitor:{monitor.id}:down",
        monitor_name=monitor.name,
    )

    # Completed AI analysis with code-related hypothesis citing source_file
    analysis = AiAnalysis(
        organization_id=org.id,
        incident_id=inc.id,
        status=JobStatus.COMPLETED,
        trigger=AnalysisTrigger.MANUAL,
        requested_by_user_id=owner.id,
        used_source_code=True,
        provider="fake",
        model="stackwatch-fake-v1",
        prompt_version="rca-1.0",
        evidence=[
            {
                "id": "ev_1",
                "kind": "incident",
                "title": "Incident summary",
                "data": {"title": "Checkout timeout"},
                "source_ref": f"incident:{inc.id}",
            },
            {
                "id": "ev_2",
                "kind": "source_file",
                "title": "Source excerpt: src/checkout.py",
                "data": {"path": "src/checkout.py", "excerpt": "timeout_ms = 200"},
                "source_ref": f"repo:{repo.id}:src/checkout.py",
            },
        ],
        result={
            "summary": "Timeout threshold too tight.",
            "impact": "Requests failed.",
            "hypotheses": [
                {
                    "title": "Low timeout threshold in checkout handler",
                    "explanation": "Matches 200ms cutoff.",
                    "confidence": Confidence.MEDIUM.value,
                    "evidence_ids": ["ev_1", "ev_2"],
                    "suggested_checks": [],
                    "relates_to_code": True,
                }
            ],
            "recommended_actions": [],
            "deployment_correlation": {
                "deployment_evidence_id": None,
                "assessment": "unknown",
                "reasoning": "Test fixture.",
            },
            "missing_evidence": [],
            "needs_source_code": True,
        },
        completed_at=utcnow(),
    )
    db_session.add(analysis)
    db_session.flush()

    # Without grant -> 403 code_access_required
    with pytest.raises(ForbiddenError) as exc_req:
        suggestions_service.request_code_suggestion(
            db_session, analysis=analysis, user=owner, hypothesis_index=0
        )
    assert exc_req.value.code == "code_access_required"

    redis = FakeRedis()
    github_service.grant_project_code_access(
        db_session,
        project=project,
        actor=owner,
        data=CodeAccessGrantRequest(scope=CodeAccessScope.READ, acknowledge=True),
        redis_client=redis,  # type: ignore[arg-type]
    )

    head_sha = "b" * 40
    respx.post("https://api.github.test/app/installations/777002/access_tokens").mock(
        return_value=httpx.Response(201, json={"token": "ghs_sug_read_tok"})
    )
    respx.get("https://api.github.test/repos/acme/checkout-api/branches/main").mock(
        return_value=httpx.Response(200, json={"name": "main", "commit": {"sha": head_sha}})
    )
    py_file = "def pay(timeout_ms: int = 200):\n    return timeout_ms\n"
    respx.get(
        f"https://api.github.test/repos/acme/checkout-api/contents/src/checkout.py?ref={head_sha}"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "type": "file",
                "sha": "e" * 40,
                "size": len(py_file.encode()),
                "content": base64.b64encode(py_file.encode()).decode(),
            },
        )
    )

    sug = suggestions_service.request_code_suggestion(
        db_session,
        analysis=analysis,
        user=owner,
        hypothesis_index=0,
        redis_client=redis,  # type: ignore[arg-type]
    )
    assert sug.status == SuggestionStatus.GENERATING
    assert sug.base_sha == head_sha

    done = suggestions_service.generate_code_suggestion(
        db_session,
        suggestion_id=sug.id,
        provider_override=FakeLLMProvider(),
        redis_client=redis,  # type: ignore[arg-type]
    )
    assert done.status == SuggestionStatus.READY
    assert done.diff_sha256 is not None and len(done.diff_sha256) == 64
    assert "timeout_ms: int = 2000" in (done.unified_diff or "")
    assert done.confidence == Confidence.MEDIUM

    # Daily limit (2/day)
    sug2 = suggestions_service.request_code_suggestion(
        db_session,
        analysis=analysis,
        user=owner,
        hypothesis_index=0,
        redis_client=redis,  # type: ignore[arg-type]
    )
    assert sug2.id != sug.id
    with pytest.raises(RateLimitedError) as exc_lim:
        suggestions_service.request_code_suggestion(
            db_session,
            analysis=analysis,
            user=owner,
            hypothesis_index=0,
            redis_client=redis,  # type: ignore[arg-type]
        )
    assert exc_lim.value.code == "daily_limit_reached"

    # Cross-org isolation
    assert (
        suggestion_queries.get_suggestion_for_user(
            db_session, suggestion_id=sug.id, user_id=outsider.id
        )
        is None
    )

    # Reject suggestion + verify audit & incident events
    rejected = suggestions_service.reject_code_suggestion(
        db_session, suggestion=done, user=owner, reason="Prefer config env var instead"
    )
    assert rejected.status == SuggestionStatus.REJECTED

    ev_kinds = list(
        db_session.scalars(
            select(IncidentEvent.kind).where(IncidentEvent.incident_id == inc.id)
        ).all()
    )
    assert "suggestion_generated" in ev_kinds
    assert "suggestion_rejected" in ev_kinds

    # Installation deleted webhook revokes active grant
    assert (
        db_session.scalar(select(CodeAccessGrant).where(CodeAccessGrant.id == project.id)) is None
    )
    get_settings.cache_clear()
