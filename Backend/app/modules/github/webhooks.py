"""GitHub webhook signature verification and pure payload mapping helpers."""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.core.time import parse_dt, utcnow
from app.modules.github.enums import GithubAppKind


def verify_github_signature(
    *,
    raw_body: bytes,
    signature_header: str | None,
    primary_secret: str,
    previous_secret: str = "",
) -> bool:
    """Verify X-Hub-Signature-256 against primary or rotating previous secret in constant time."""
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    presented = signature_header.removeprefix("sha256=").strip().lower()
    if len(presented) != 64:
        return False

    secrets_to_try = [s for s in (primary_secret.strip(), previous_secret.strip()) if s]
    if not secrets_to_try:
        return False

    for secret in secrets_to_try:
        expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        if hmac.compare_digest(presented, expected):
            return True
    return False


@dataclass(frozen=True, slots=True)
class MappedDeploymentEvent:
    """Normalized deployment record derived from a GitHub webhook payload."""

    repo_github_id: int
    source: str  # "github_deployment" | "workflow_run" | "push"
    external_id: str
    environment: str
    status: str  # "pending" | "in_progress" | "success" | "failure" | "error" | "inactive"
    commit_sha: str | None
    commit_message: str | None
    commit_author: str | None
    ref: str | None
    html_url: str | None
    started_at: datetime
    finished_at: datetime | None
    branch_name: str | None = None
    workflow_name: str | None = None


def _safe_dt(value: Any, default: datetime) -> datetime:
    if isinstance(value, str) and value:
        try:
            return parse_dt(value)
        except ValueError:
            return default
    return default


def _str_or_none(value: Any, max_len: int) -> str | None:
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned[:max_len] if cleaned else None
    return None


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def map_deployment_webhook(
    *,
    app_kind: GithubAppKind,
    event: str,
    action: str | None,
    payload: dict[str, Any],
) -> MappedDeploymentEvent | None:
    """Map deployment, deployment_status, workflow_run, or push payloads into normalized records."""
    repo = payload.get("repository")
    if not isinstance(repo, dict) or not isinstance(repo.get("id"), int):
        return None
    repo_id = int(repo["id"])
    now = utcnow()

    if app_kind == GithubAppKind.CORE and event == "deployment" and action == "created":
        dep = payload.get("deployment")
        if not isinstance(dep, dict) or not isinstance(dep.get("id"), int):
            return None
        creator = _as_dict(dep.get("creator"))
        return MappedDeploymentEvent(
            repo_github_id=repo_id,
            source="github_deployment",
            external_id=str(dep["id"])[:100],
            environment=str(dep.get("environment") or "production")[:40],
            status="pending",
            commit_sha=_str_or_none(dep.get("sha"), 40),
            commit_message=_str_or_none(dep.get("description"), 1000),
            commit_author=_str_or_none(creator.get("login"), 200),
            ref=_str_or_none(dep.get("ref"), 255),
            html_url=_str_or_none(dep.get("url"), 500),
            started_at=_safe_dt(dep.get("created_at"), now),
            finished_at=None,
        )

    if app_kind == GithubAppKind.CORE and event == "deployment_status" and action == "created":
        dep = payload.get("deployment")
        dep_status = payload.get("deployment_status")
        if (
            not isinstance(dep, dict)
            or not isinstance(dep.get("id"), int)
            or not isinstance(dep_status, dict)
        ):
            return None
        raw_state = str(dep_status.get("state") or "pending").lower()
        status_map = {
            "pending": "pending",
            "queued": "pending",
            "in_progress": "in_progress",
            "success": "success",
            "failure": "failure",
            "error": "error",
            "inactive": "inactive",
        }
        mapped_status = status_map.get(raw_state)
        if mapped_status is None:
            return None
        creator = _as_dict(dep.get("creator"))
        is_terminal = mapped_status in ("success", "failure", "error", "inactive")
        started_at = _safe_dt(dep.get("created_at"), now)
        finished_at = (
            _safe_dt(dep_status.get("updated_at") or dep_status.get("created_at"), now)
            if is_terminal
            else None
        )
        html_url = _str_or_none(
            dep_status.get("target_url") or dep_status.get("log_url") or dep.get("url"), 500
        )
        return MappedDeploymentEvent(
            repo_github_id=repo_id,
            source="github_deployment",
            external_id=str(dep["id"])[:100],
            environment=str(dep.get("environment") or "production")[:40],
            status=mapped_status,
            commit_sha=_str_or_none(dep.get("sha"), 40),
            commit_message=_str_or_none(
                dep_status.get("description") or dep.get("description"), 1000
            ),
            commit_author=_str_or_none(creator.get("login"), 200),
            ref=_str_or_none(dep.get("ref"), 255),
            html_url=html_url,
            started_at=started_at,
            finished_at=finished_at,
        )

    if app_kind == GithubAppKind.CORE and event == "workflow_run" and action == "completed":
        run = payload.get("workflow_run")
        if not isinstance(run, dict) or not isinstance(run.get("id"), int):
            return None
        conclusion = str(run.get("conclusion") or "").lower()
        if conclusion == "success":
            mapped_status = "success"
        elif conclusion in ("failure", "timed_out"):
            mapped_status = "failure"
        else:
            return None
        head_commit = _as_dict(run.get("head_commit"))
        author_obj = _as_dict(head_commit.get("author"))
        branch = _str_or_none(run.get("head_branch"), 255)
        wf_name = _str_or_none(run.get("name"), 255)
        started_at = _safe_dt(run.get("run_started_at") or run.get("created_at"), now)
        finished_at = _safe_dt(run.get("updated_at"), now)
        return MappedDeploymentEvent(
            repo_github_id=repo_id,
            source="workflow_run",
            external_id=str(run["id"])[:100],
            environment="production",
            status=mapped_status,
            commit_sha=_str_or_none(run.get("head_sha"), 40),
            commit_message=_str_or_none(head_commit.get("message"), 1000),
            commit_author=_str_or_none(author_obj.get("name"), 200),
            ref=branch,
            html_url=_str_or_none(run.get("html_url"), 500),
            started_at=started_at,
            finished_at=finished_at,
            branch_name=branch,
            workflow_name=wf_name,
        )

    if app_kind == GithubAppKind.CODE_ACCESS and event == "push":
        ref = _str_or_none(payload.get("ref"), 255)
        after_sha = _str_or_none(payload.get("after"), 40)
        if not ref or not ref.startswith("refs/heads/") or not after_sha:
            return None
        if set(after_sha) == {"0"} or payload.get("deleted") is True:
            return None
        branch = ref.removeprefix("refs/heads/")
        head_commit = _as_dict(payload.get("head_commit"))
        author_obj = _as_dict(head_commit.get("author"))
        pusher = _as_dict(payload.get("pusher"))
        commit_ts = _safe_dt(head_commit.get("timestamp"), now)
        return MappedDeploymentEvent(
            repo_github_id=repo_id,
            source="push",
            external_id=after_sha[:100],
            environment="production",
            status="success",
            commit_sha=after_sha,
            commit_message=_str_or_none(head_commit.get("message"), 1000),
            commit_author=_str_or_none(author_obj.get("name") or pusher.get("name"), 200),
            ref=branch,
            html_url=_str_or_none(head_commit.get("url") or payload.get("compare"), 500),
            started_at=commit_ts,
            finished_at=commit_ts,
            branch_name=branch,
        )

    return None
