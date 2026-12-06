"""PostgreSQL-backed integration and API tests for Phase 9 (Approval PRs & fix verification)."""

from __future__ import annotations

import base64
import json
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.ai.enums import AnalysisTrigger, Confidence, JobStatus
from app.modules.ai.models import AiAnalysis
from app.modules.ai.schemas import FileChange
from app.modules.audit.models import AuditLog
from app.modules.checks.models import CheckResult
from app.modules.deployments.enums import DeploymentStatus
from app.modules.github import service as github_service
from app.modules.github.enums import CodeAccessScope, GithubAppKind, WebhookDeliveryStatus
from app.modules.github.models import GithubInstallation, GithubWebhookDelivery, Repository
from app.modules.github.schemas import CodeAccessGrantRequest
from app.modules.incidents.enums import IncidentSeverity, IncidentType
from app.modules.incidents.models import Incident, IncidentEvent
from app.modules.monitors.models import Monitor
from app.modules.organizations.enums import MembershipRole
from app.modules.organizations.models import Organization
from app.modules.projects.models import Project
from app.modules.suggestions import diffing, pr_service
from app.modules.suggestions.enums import (
    PrChecksStatus,
    PullRequestStatus,
    RiskLevel,
    SuggestionStatus,
    VerificationStatus,
)
from app.modules.suggestions.models import CodeSuggestion, PullRequestProposal
from app.modules.suggestions.schemas import PullRequestCreateRequest
from app.modules.users.models import User
from tests.conftest import FakeRedis
from tests.factories import (
    make_deployment,
    make_incident,
    make_membership,
    make_monitor,
    make_org,
    make_project,
    make_session,
    make_user,
)

_ORIGINAL_PY = "def checkout(timeout_ms=200):\n    limit = 200\n    return limit\n"
_ORIG_FILE_SHA = "a" * 40
_BASE_SHA = "1" * 40
_TREE_SHA = "2" * 40
_BLOB_SHA = "3" * 40
_NEW_TREE_SHA = "4" * 40
_PR_COMMIT_SHA = "5" * 40
_MERGE_COMMIT_SHA = "6" * 40


def _make_rsa_keypair_file(tmp_path: Path) -> Path:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    key_file = tmp_path / "phase9_code_app.pem"
    key_file.write_bytes(pem)
    return key_file


def _configure_github_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pem_path = _make_rsa_keypair_file(tmp_path)
    monkeypatch.setenv("GITHUB_CODE_APP_ID", "77999")
    monkeypatch.setenv("GITHUB_CODE_APP_PRIVATE_KEY_PATH", str(pem_path))
    monkeypatch.setenv("GITHUB_API_BASE_URL", "https://api.github.test")
    from app.core.config import get_settings
    from app.modules.github.client import _load_private_key

    _load_private_key.cache_clear()
    get_settings.cache_clear()


def _auth_cookies(pg_client: TestClient, db: Session, user: User) -> dict[str, str]:
    _, raw_token = make_session(db, user=user)
    pg_client.cookies.set("sw_session", raw_token)
    pg_client.cookies.set("sw_csrf", "csrf-phase9")
    return {"X-CSRF-Token": "csrf-phase9"}


def _setup_ready_suggestion(
    db: Session,
    *,
    grant_scope: CodeAccessScope | None = CodeAccessScope.READ_WRITE,
) -> tuple[
    User,
    User,
    Organization,
    Project,
    Monitor,
    GithubInstallation,
    Repository,
    Incident,
    CodeSuggestion,
]:
    owner = make_user(db, email=f"p9-owner-{uuid4().hex[:6]}@example.com", full_name="Org Admin")
    member = make_user(db, email=f"p9-member-{uuid4().hex[:6]}@example.com", full_name="Org Member")
    org = make_org(db, owner=owner)
    make_membership(db, org=org, user=member, role=MembershipRole.MEMBER)
    project = make_project(db, org=org)
    monitor = make_monitor(db, project=project, url="https://shop.example.com/checkout")

    inst = GithubInstallation(
        organization_id=org.id,
        app_kind=GithubAppKind.CODE_ACCESS,
        github_installation_id=991000 + int(uuid4().int % 9000),
        account_login="acme",
        account_type="Organization",
        account_github_id=9009,
        repository_selection="selected",
        permissions={"metadata": "read", "contents": "write", "pull_requests": "write"},
    )
    db.add(inst)
    db.flush()

    repo = Repository(
        organization_id=org.id,
        github_repo_id=661000 + int(uuid4().int % 9000),
        full_name="acme/checkout-api",
        default_branch="main",
        is_private=True,
        html_url="https://github.com/acme/checkout-api",
        code_installation_id=inst.id,
    )
    db.add(repo)
    db.flush()
    project.repository_id = repo.id
    db.flush()

    if grant_scope is not None:
        github_service.grant_project_code_access(
            db,
            project=project,
            actor=owner,
            data=CodeAccessGrantRequest(scope=grant_scope, acknowledge=True),
            redis_client=FakeRedis(),  # type: ignore[arg-type]
        )

    inc = make_incident(
        db,
        project=project,
        monitor=monitor,
        incident_type=IncidentType.MONITOR_DOWN,
        severity=IncidentSeverity.CRITICAL,
        title="Checkout timeout 502",
    )

    analysis = AiAnalysis(
        organization_id=org.id,
        incident_id=inc.id,
        status=JobStatus.COMPLETED,
        trigger=AnalysisTrigger.MANUAL,
        provider="fake",
        model="fake-model",
        prompt_version="root_cause_v1",
        result={
            "summary": "Checkout timeout threshold too low.",
            "hypotheses": [{"title": "Increase checkout limit", "confidence": "high"}],
        },
        created_at=utcnow(),
    )
    db.add(analysis)
    db.flush()

    built = diffing.build_suggestion_diff(
        [
            FileChange(
                path="src/checkout.py",
                original_snippet="    limit = 200",
                suggested_snippet="    limit = 2000",
                explanation="Increase checkout limit to 2000 ms.",
            )
        ],
        {"src/checkout.py": (_ORIGINAL_PY, _ORIG_FILE_SHA)},
    )

    suggestion = CodeSuggestion(
        organization_id=org.id,
        incident_id=inc.id,
        analysis_id=analysis.id,
        repository_id=repo.id,
        hypothesis_index=0,
        status=SuggestionStatus.READY,
        base_sha=_BASE_SHA,
        files=[f.model_dump() for f in built.files],
        unified_diff=built.unified_diff,
        diff_sha256=built.diff_sha256,
        rationale="Increase limit from 200 to 2000 ms to avoid premature timeout.",
        risk=RiskLevel.LOW,
        confidence=Confidence.HIGH,
        test_suggestions=["Run pytest tests/test_checkout.py"],
        created_at=utcnow(),
    )
    db.add(suggestion)
    db.flush()
    return owner, member, org, project, monitor, inst, repo, inc, suggestion


@pytest.mark.db
def test_ac_20_1_preconditions_role_grant_hash_repo_draft_and_idempotency(
    pg_client: TestClient,
    db_session: Session,
) -> None:
    owner, member, _org, project, _mon, _inst, repo, inc, suggestion = _setup_ready_suggestion(
        db_session, grant_scope=CodeAccessScope.READ
    )
    base_url = f"/api/v1/code-suggestions/{suggestion.id}/pull-request"
    valid_payload = {
        "diff_sha256": suggestion.diff_sha256,
        "confirm_repository_full_name": repo.full_name,
        "title": "Increase checkout timeout threshold",
        "draft": True,
    }

    # 1. Member lacks ADMIN permission -> 403
    member_headers = _auth_cookies(pg_client, db_session, member)
    resp_member = pg_client.post(base_url, json=valid_payload, headers=member_headers)
    assert resp_member.status_code == 403

    # 2. Admin with only READ grant -> 403 code_access_write_required
    owner_headers = _auth_cookies(pg_client, db_session, owner)
    resp_ro = pg_client.post(base_url, json=valid_payload, headers=owner_headers)
    assert resp_ro.status_code == 403
    assert resp_ro.json()["error"]["code"] == "code_access_write_required"

    # Upgrade grant to READ_WRITE
    github_service.grant_project_code_access(
        db_session,
        project=project,
        actor=owner,
        data=CodeAccessGrantRequest(scope=CodeAccessScope.READ_WRITE, acknowledge=True),
        redis_client=FakeRedis(),  # type: ignore[arg-type]
    )

    # 3. draft=False -> 422
    resp_nondraft = pg_client.post(
        base_url, json={**valid_payload, "draft": False}, headers=owner_headers
    )
    assert resp_nondraft.status_code == 422

    # 4. Wrong diff hash -> 409 diff_changed
    resp_diff = pg_client.post(
        base_url, json={**valid_payload, "diff_sha256": "0" * 64}, headers=owner_headers
    )
    assert resp_diff.status_code == 409
    assert resp_diff.json()["error"]["code"] == "diff_changed"

    # 5. Wrong repository confirmation -> 422
    resp_repo = pg_client.post(
        base_url,
        json={**valid_payload, "confirm_repository_full_name": "acme/wrong-repo"},
        headers=owner_headers,
    )
    assert resp_repo.status_code == 422

    # 6. Non-ready suggestion -> 409 suggestion_not_ready
    suggestion.status = SuggestionStatus.GENERATING
    db_session.flush()
    resp_not_ready = pg_client.post(base_url, json=valid_payload, headers=owner_headers)
    assert resp_not_ready.status_code == 409
    assert resp_not_ready.json()["error"]["code"] == "suggestion_not_ready"

    suggestion.status = SuggestionStatus.READY
    db_session.flush()

    # 7. Happy path approval -> 202 + audit + incident event
    resp_ok = pg_client.post(base_url, json=valid_payload, headers=owner_headers)
    assert resp_ok.status_code == 202
    data = resp_ok.json()["data"]
    assert data["status"] == PullRequestStatus.CREATING.value
    assert data["branch_name"] == f"stackwatch/suggestion-{str(suggestion.id)[:8]}"
    assert data["approved_by_user_id"] == str(owner.id)
    assert data["approved_diff_sha256"] == suggestion.diff_sha256

    # 8. Idempotent repeat POST -> 200 returning existing proposal
    resp_repeat = pg_client.post(base_url, json=valid_payload, headers=owner_headers)
    assert resp_repeat.status_code == 200
    assert resp_repeat.json()["data"]["id"] == data["id"]

    # GET endpoint returns the same proposal
    resp_get = pg_client.get(base_url)
    assert resp_get.status_code == 200
    assert resp_get.json()["data"]["id"] == data["id"]

    audit = db_session.scalar(
        select(AuditLog).where(
            AuditLog.action == "pull_request.approved",
            AuditLog.target_id == data["id"],
        )
    )
    assert audit is not None
    ev = db_session.scalar(
        select(IncidentEvent).where(
            IncidentEvent.incident_id == inc.id,
            IncidentEvent.kind == "pr_approved",
        )
    )
    assert ev is not None


@pytest.mark.db
@respx.mock
def test_ac_20_2_draft_pr_execution_never_calls_merge_and_handles_base_changed(
    pg_client: TestClient,
    db_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_github_env(tmp_path, monkeypatch)
    owner, _mem, _org, _proj, _mon, inst, repo, inc, suggestion = _setup_ready_suggestion(
        db_session
    )
    headers = _auth_cookies(pg_client, db_session, owner)

    approve_resp = pg_client.post(
        f"/api/v1/code-suggestions/{suggestion.id}/pull-request",
        json={
            "diff_sha256": suggestion.diff_sha256,
            "confirm_repository_full_name": repo.full_name,
            "draft": True,
        },
        headers=headers,
    )
    assert approve_resp.status_code == 202
    proposal = db_session.get(PullRequestProposal, approve_resp.json()["data"]["id"])
    assert proposal is not None
    branch = proposal.branch_name

    # Strict respx stubs for Git Data + Draft PR creation
    respx.post(
        f"https://api.github.test/app/installations/{inst.github_installation_id}/access_tokens"
    ).mock(return_value=httpx.Response(201, json={"token": "ghs_write_tok"}))
    respx.get(f"https://api.github.test/repos/{repo.full_name}/branches/main").mock(
        return_value=httpx.Response(200, json={"commit": {"sha": _BASE_SHA}})
    )
    respx.get(
        f"https://api.github.test/repos/{repo.full_name}/contents/src/checkout.py?ref={_BASE_SHA}"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "type": "file",
                "sha": _ORIG_FILE_SHA,
                "content": base64.b64encode(_ORIGINAL_PY.encode()).decode(),
            },
        )
    )
    respx.get(f"https://api.github.test/repos/{repo.full_name}/git/ref/heads/{branch}").mock(
        return_value=httpx.Response(404, json={"message": "Not Found"})
    )
    respx.post(f"https://api.github.test/repos/{repo.full_name}/git/refs").mock(
        return_value=httpx.Response(201, json={"object": {"sha": _BASE_SHA}})
    )
    respx.get(f"https://api.github.test/repos/{repo.full_name}/git/commits/{_BASE_SHA}").mock(
        return_value=httpx.Response(200, json={"sha": _BASE_SHA, "tree": {"sha": _TREE_SHA}})
    )
    blob_route = respx.post(f"https://api.github.test/repos/{repo.full_name}/git/blobs").mock(
        return_value=httpx.Response(201, json={"sha": _BLOB_SHA})
    )
    respx.post(f"https://api.github.test/repos/{repo.full_name}/git/trees").mock(
        return_value=httpx.Response(201, json={"sha": _NEW_TREE_SHA})
    )
    respx.post(f"https://api.github.test/repos/{repo.full_name}/git/commits").mock(
        return_value=httpx.Response(201, json={"sha": _PR_COMMIT_SHA})
    )
    respx.patch(f"https://api.github.test/repos/{repo.full_name}/git/refs/heads/{branch}").mock(
        return_value=httpx.Response(200, json={"object": {"sha": _PR_COMMIT_SHA}})
    )
    respx.get(
        f"https://api.github.test/repos/{repo.full_name}/pulls?head=acme%3A{branch}&state=all"
    ).mock(return_value=httpx.Response(200, json=[]))
    create_pr_route = respx.post(f"https://api.github.test/repos/{repo.full_name}/pulls").mock(
        return_value=httpx.Response(
            201,
            json={
                "number": 42,
                "html_url": f"https://github.com/{repo.full_name}/pull/42",
                "draft": True,
                "head": {"ref": branch, "sha": _PR_COMMIT_SHA},
                "base": {"ref": "main"},
            },
        )
    )

    redis = FakeRedis()
    updated = pr_service.execute_create_pull_request(
        db_session,
        proposal_id=proposal.id,
        redis_client=redis,  # type: ignore[arg-type]
    )
    assert updated.status == PullRequestStatus.OPEN
    assert updated.github_pr_number == 42
    assert updated.github_pr_url == f"https://github.com/{repo.full_name}/pull/42"
    assert updated.head_sha == _PR_COMMIT_SHA
    assert suggestion.status == SuggestionStatus.PR_CREATED

    # Assert blob updated the target line properly
    blob_payload = json.loads(blob_route.calls[0].request.content.decode())
    assert "limit = 2000" in blob_payload["content"]
    assert "limit = 200\n" not in blob_payload["content"]

    # Assert PR creation sends draft=True, StackWatch footer, and NEVER calls /merge!
    pr_req_body = json.loads(create_pr_route.calls[0].request.content.decode())
    assert pr_req_body["draft"] is True
    assert "StackWatch will never merge or deploy it." in pr_req_body["body"]
    assert not any("/merge" in str(call.request.url) for call in respx.calls)

    assert (
        db_session.scalar(
            select(AuditLog).where(
                AuditLog.action == "pull_request.created",
                AuditLog.target_id == str(proposal.id),
            )
        )
        is not None
    )
    assert (
        db_session.scalar(
            select(IncidentEvent).where(
                IncidentEvent.incident_id == inc.id,
                IncidentEvent.kind == "pr_created",
            )
        )
        is not None
    )

    # Separate proposal failing cleanly on base_changed marks suggestion stale
    _o2, _m2, _org2, _p2, _mn2, inst2, repo2, _inc2, sug2 = _setup_ready_suggestion(db_session)
    prop2, _ = pr_service.approve_and_request_pr(
        db_session,
        suggestion=sug2,
        user=_o2,
        data=PullRequestCreateRequest(
            diff_sha256=sug2.diff_sha256 or "",
            confirm_repository_full_name=repo2.full_name,
            draft=True,
        ),
    )
    respx.post(
        f"https://api.github.test/app/installations/{inst2.github_installation_id}/access_tokens"
    ).mock(return_value=httpx.Response(201, json={"token": "ghs_tok2"}))
    respx.get(f"https://api.github.test/repos/{repo2.full_name}/branches/main").mock(
        return_value=httpx.Response(200, json={"commit": {"sha": "7" * 40}})
    )
    respx.get(
        f"https://api.github.test/repos/{repo2.full_name}/contents/src/checkout.py?ref={'7' * 40}"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "type": "file",
                "sha": "9" * 40,
                "content": base64.b64encode(_ORIGINAL_PY.encode()).decode(),
            },
        )
    )
    failed_prop = pr_service.execute_create_pull_request(
        db_session,
        proposal_id=prop2.id,
        redis_client=redis,  # type: ignore[arg-type]
    )
    assert failed_prop.status == PullRequestStatus.FAILED
    assert failed_prop.error_code == "base_changed"
    assert sug2.status == SuggestionStatus.STALE


def _record_webhook_delivery(
    db: Session,
    *,
    inst: GithubInstallation,
    event: str,
    action: str | None,
    payload: dict[str, Any],
) -> GithubWebhookDelivery:
    delivery = GithubWebhookDelivery(
        delivery_id=f"deliv-{uuid4().hex}",
        app_kind=GithubAppKind.CODE_ACCESS,
        github_installation_id=inst.github_installation_id,
        event=event,
        action=action,
        payload=payload,
        status=WebhookDeliveryStatus.RECEIVED,
        received_at=utcnow(),
    )
    db.add(delivery)
    db.flush()
    return delivery


@pytest.mark.db
@respx.mock
def test_ac_21_1_webhooks_and_fix_verification_outcomes(
    db_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_github_env(tmp_path, monkeypatch)
    owner, _mem, org, project, monitor, inst, repo, inc, suggestion = _setup_ready_suggestion(
        db_session
    )
    now = utcnow()
    inc.opened_at = now - timedelta(hours=3)
    db_session.flush()

    # Create open PR proposal directly ready for webhook & verification flow
    proposal = PullRequestProposal(
        organization_id=org.id,
        code_suggestion_id=suggestion.id,
        approved_by_user_id=owner.id,
        approved_at=now - timedelta(minutes=80),
        approved_diff_sha256=suggestion.diff_sha256 or ("0" * 64),
        branch_name=f"stackwatch/suggestion-{str(suggestion.id)[:8]}",
        github_pr_number=77,
        github_pr_url=f"https://github.com/{repo.full_name}/pull/77",
        head_sha=_PR_COMMIT_SHA,
        status=PullRequestStatus.OPEN,
        checks_status=PrChecksStatus.NONE,
        verification_status=VerificationStatus.NOT_STARTED,
        verification_details={},
    )
    db_session.add(proposal)
    db_session.flush()

    # 1. check_run failure -> failure, then check_run success -> success
    d1 = _record_webhook_delivery(
        db_session,
        inst=inst,
        event="check_run",
        action="completed",
        payload={
            "repository": {"id": repo.github_repo_id},
            "check_run": {
                "name": "pytest",
                "head_sha": _PR_COMMIT_SHA,
                "status": "completed",
                "conclusion": "failure",
            },
        },
    )
    assert pr_service.process_suggestions_webhook_event(db_session, d1.delivery_id) == "processed"
    db_session.refresh(proposal)
    assert proposal.checks_status == PrChecksStatus.FAILURE

    d2 = _record_webhook_delivery(
        db_session,
        inst=inst,
        event="check_run",
        action="completed",
        payload={
            "repository": {"id": repo.github_repo_id},
            "check_run": {
                "name": "pytest",
                "head_sha": _PR_COMMIT_SHA,
                "status": "completed",
                "conclusion": "success",
            },
        },
    )
    pr_service.process_suggestions_webhook_event(db_session, d2.delivery_id)
    db_session.refresh(proposal)
    assert proposal.checks_status.value == PrChecksStatus.SUCCESS.value

    # 2. pull_request closed + merged -> MERGED and verification_status -> PENDING
    d3 = _record_webhook_delivery(
        db_session,
        inst=inst,
        event="pull_request",
        action="closed",
        payload={
            "action": "closed",
            "repository": {"id": repo.github_repo_id},
            "pull_request": {
                "number": 77,
                "merged": True,
                "merge_commit_sha": _MERGE_COMMIT_SHA,
                "head": {"sha": _PR_COMMIT_SHA},
            },
        },
    )
    pr_service.process_suggestions_webhook_event(db_session, d3.delivery_id)
    db_session.refresh(proposal)
    assert proposal.status == PullRequestStatus.MERGED
    assert proposal.merge_commit_sha == _MERGE_COMMIT_SHA
    assert proposal.verification_status == VerificationStatus.PENDING
    assert (
        db_session.scalar(
            select(IncidentEvent).where(
                IncidentEvent.incident_id == inc.id,
                IncidentEvent.kind == "pr_merged",
            )
        )
        is not None
    )

    # 3. Deployment succeeding with a follow-up commit containing merge commit via compare_commits
    deploy_sha = "7" * 40
    respx.post(
        f"https://api.github.test/app/installations/{inst.github_installation_id}/access_tokens"
    ).mock(return_value=httpx.Response(201, json={"token": "ghs_cmp_tok"}))
    respx.get(
        f"https://api.github.test/repos/{repo.full_name}/compare/{_MERGE_COMMIT_SHA}...{deploy_sha}"
    ).mock(return_value=httpx.Response(200, json={"status": "ahead", "files": []}))

    dep = make_deployment(db_session, project=project, status=DeploymentStatus.SUCCESS)
    dep.commit_sha = deploy_sha
    dep.finished_at = now - timedelta(minutes=65)
    db_session.flush()

    matched_count = pr_service.match_deployment_to_merged_prs(
        db_session,
        deployment_id=dep.id,
        redis_client=FakeRedis(),  # type: ignore[arg-type]
    )
    assert matched_count == 1
    db_session.refresh(proposal)
    assert proposal.verification_deployment_id == dep.id
    assert proposal.verification_window_ends_at == dep.finished_at + timedelta(minutes=60)

    # 4. Seed 25 baseline healthy checks + 25 healthy post-deploy checks -> VERIFIED via dispatch
    for i in range(25):
        t_base = inc.opened_at - timedelta(minutes=20 + i)
        db_session.add(
            CheckResult(
                checked_at=t_base,
                monitor_id=monitor.id,
                organization_id=org.id,
                scheduled_at=t_base,
                attempt=1,
                success=True,
                status_code=200,
                response_time_ms=120,
            )
        )
        t_post = dep.finished_at + timedelta(minutes=1 + i)
        db_session.add(
            CheckResult(
                checked_at=t_post,
                monitor_id=monitor.id,
                organization_id=org.id,
                scheduled_at=t_post,
                attempt=1,
                success=True,
                status_code=200,
                response_time_ms=130,
            )
        )
    db_session.flush()

    summary = pr_service.dispatch_due_verifications(db_session)
    assert summary["evaluated"] >= 1
    db_session.refresh(proposal)
    assert proposal.verification_status.value == VerificationStatus.VERIFIED.value
    assert (
        db_session.scalar(
            select(IncidentEvent).where(
                IncidentEvent.incident_id == inc.id,
                IncidentEvent.kind == "pr_verified",
            )
        )
        is not None
    )

    # 5. Elevated error rate / monitor down in post-fix window -> NOT_VERIFIED
    proposal.verification_status = VerificationStatus.PENDING
    db_session.flush()
    for i in range(25):
        t_bad = dep.finished_at + timedelta(minutes=30 + i)
        db_session.add(
            CheckResult(
                checked_at=t_bad,
                monitor_id=monitor.id,
                organization_id=org.id,
                scheduled_at=t_bad,
                attempt=1,
                success=False,
                status_code=500,
                response_time_ms=900,
            )
        )
    db_session.flush()
    pr_service.evaluate_verification(db_session, proposal=proposal)
    assert proposal.verification_status == VerificationStatus.NOT_VERIFIED

    # 6. Stale merged proposal > 7 days without deployment expires to INCONCLUSIVE
    _o3, _m3, org3, _p3, _mn3, _i3, _r3, _inc3, sug3 = _setup_ready_suggestion(db_session)
    stale_prop = PullRequestProposal(
        organization_id=org3.id,
        code_suggestion_id=sug3.id,
        approved_by_user_id=_o3.id,
        approved_at=now - timedelta(days=9),
        approved_diff_sha256=sug3.diff_sha256 or ("0" * 64),
        branch_name=f"stackwatch/suggestion-{str(sug3.id)[:8]}",
        github_pr_number=88,
        status=PullRequestStatus.MERGED,
        merge_commit_sha="8" * 40,
        verification_status=VerificationStatus.PENDING,
        updated_at=now - timedelta(days=8),
    )
    db_session.add(stale_prop)
    db_session.flush()

    summary2 = pr_service.dispatch_due_verifications(db_session)
    assert summary2["expired"] >= 1
    db_session.refresh(stale_prop)
    assert stale_prop.verification_status == VerificationStatus.INCONCLUSIVE
    assert stale_prop.verification_details.get("reason") == "no_deployment_within_7_days"
