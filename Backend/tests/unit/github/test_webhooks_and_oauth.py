"""Unit tests for GitHub webhook signature verification, OAuth state, and event mapping."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from pathlib import Path
from uuid import uuid4

import pytest

from app.core.errors import BadRequestError
from app.core.middleware import _origin_matches
from app.modules.github.enums import GithubAppKind
from app.modules.github.service import decode_and_verify_oauth_state, encode_oauth_state
from app.modules.github.webhooks import map_deployment_webhook, verify_github_signature

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "github"


def _sign_body(secret: str, body: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def test_github_signature_verification_and_rotation() -> None:
    body = b'{"action":"created"}'
    primary = "primary-webhook-secret-123"
    previous = "previous-webhook-secret-999"

    sig_primary = _sign_body(primary, body)
    sig_previous = _sign_body(previous, body)

    assert verify_github_signature(
        raw_body=body,
        signature_header=sig_primary,
        primary_secret=primary,
        previous_secret=previous,
    )
    assert verify_github_signature(
        raw_body=body,
        signature_header=sig_previous,
        primary_secret=primary,
        previous_secret=previous,
    )
    assert not verify_github_signature(
        raw_body=body,
        signature_header=None,
        primary_secret=primary,
    )
    assert not verify_github_signature(
        raw_body=body,
        signature_header="sha1=deadbeef",
        primary_secret=primary,
    )
    assert not verify_github_signature(
        raw_body=b'{"tampered":true}',
        signature_header=sig_primary,
        primary_secret=primary,
    )


def test_oauth_state_signing_tamper_and_expiry() -> None:
    org_id = uuid4()
    user_id = uuid4()
    state = encode_oauth_state(
        organization_id=org_id,
        user_id=user_id,
        app_kind=GithubAppKind.CORE,
        nonce="nonce-123",
    )
    parsed_org, parsed_user, parsed_app, parsed_nonce = decode_and_verify_oauth_state(state)
    assert parsed_org == org_id
    assert parsed_user == user_id
    assert parsed_app == GithubAppKind.CORE
    assert parsed_nonce == "nonce-123"

    tampered = state[:-1] + ("0" if state[-1] != "0" else "1")
    with pytest.raises(BadRequestError):
        decode_and_verify_oauth_state(tampered)

    expired = encode_oauth_state(
        organization_id=org_id,
        user_id=user_id,
        app_kind=GithubAppKind.CORE,
        nonce="nonce-old",
        exp=int(time.time()) - 10,
    )
    with pytest.raises(BadRequestError):
        decode_and_verify_oauth_state(expired)


def test_webhook_fixture_mapping() -> None:
    dep_created = json.loads((FIXTURES_DIR / "deployment_created.json").read_text(encoding="utf-8"))
    mapped = map_deployment_webhook(
        app_kind=GithubAppKind.CORE,
        event="deployment",
        action="created",
        payload=dep_created,
    )
    assert mapped is not None
    assert mapped.source == "github_deployment"
    assert mapped.external_id == "550011"
    assert mapped.status == "pending"
    assert mapped.environment == "production"

    dep_success = json.loads(
        (FIXTURES_DIR / "deployment_status_success.json").read_text(encoding="utf-8")
    )
    mapped_ok = map_deployment_webhook(
        app_kind=GithubAppKind.CORE,
        event="deployment_status",
        action="created",
        payload=dep_success,
    )
    assert mapped_ok is not None
    assert mapped_ok.status == "success"
    assert mapped_ok.finished_at is not None

    wf_payload = json.loads(
        (FIXTURES_DIR / "workflow_run_completed.json").read_text(encoding="utf-8")
    )
    mapped_wf = map_deployment_webhook(
        app_kind=GithubAppKind.CORE,
        event="workflow_run",
        action="completed",
        payload=wf_payload,
    )
    assert mapped_wf is not None
    assert mapped_wf.source == "workflow_run"
    assert mapped_wf.workflow_name == "Deploy Production"
    assert mapped_wf.status == "success"

    push_payload = json.loads((FIXTURES_DIR / "push_main.json").read_text(encoding="utf-8"))
    # Push is now accepted on both CORE and CODE_ACCESS apps
    mapped_push_core = map_deployment_webhook(
        app_kind=GithubAppKind.CORE,
        event="push",
        action=None,
        payload=push_payload,
    )
    assert mapped_push_core is not None
    assert mapped_push_core.source == "push"
    mapped_push = map_deployment_webhook(
        app_kind=GithubAppKind.CODE_ACCESS,
        event="push",
        action=None,
        payload=push_payload,
    )
    assert mapped_push is not None
    assert mapped_push.source == "push"
    assert mapped_push.branch_name == "main"
    assert mapped_push.status == "success"


def test_dev_loopback_origin_matching() -> None:
    assert _origin_matches(
        "http://127.0.0.1:3000", "http://localhost:3000", allow_loopback_alias=True
    )
    assert not _origin_matches(
        "http://127.0.0.1:3000", "http://localhost:3000", allow_loopback_alias=False
    )
    assert not _origin_matches(
        "https://evil.example.com", "http://localhost:3000", allow_loopback_alias=True
    )
