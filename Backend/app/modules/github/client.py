"""GitHub REST API client, App JWT signing, OAuth exchange, and token caching."""

from __future__ import annotations

import json
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
import jwt
import structlog
from redis import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.crypto import decrypt_str, encrypt_str
from app.core.errors import ExternalServiceError
from app.core.http_client import external_client
from app.modules.github.enums import GithubAppKind

logger = structlog.get_logger(__name__)

_READ_TOKEN_TTL_SECONDS = 50 * 60


@lru_cache(maxsize=4)
def _load_private_key(path_str: str) -> str:
    path = Path(path_str)
    if not path.exists():
        raise ExternalServiceError("GitHub App private key is not configured.")
    return path.read_text(encoding="utf-8")


def _app_credentials(app_kind: GithubAppKind) -> tuple[str, str, str, str, str]:
    settings = get_settings()
    if app_kind == GithubAppKind.CORE:
        return (
            settings.github_app_id,
            settings.github_app_slug,
            settings.github_app_client_id,
            settings.github_app_client_secret.get_secret_value(),
            settings.github_app_private_key_path,
        )
    return (
        settings.github_code_app_id,
        settings.github_code_app_slug,
        settings.github_code_app_client_id,
        settings.github_code_app_client_secret.get_secret_value(),
        settings.github_code_app_private_key_path,
    )


def create_app_jwt(app_kind: GithubAppKind) -> str:
    """Create a short-lived RS256 GitHub App JWT (exp = now + 9 min)."""
    app_id, _slug, _client_id, _secret, key_path = _app_credentials(app_kind)
    if not app_id.strip():
        raise ExternalServiceError(f"GitHub App ID for '{app_kind.value}' is not configured.")
    private_key = _load_private_key(key_path)
    now = int(time.time())
    payload = {
        "iat": now - 60,
        "exp": now + 9 * 60,
        "iss": app_id.strip(),
    }
    return str(jwt.encode(payload, private_key, algorithm="RS256"))


def _request_with_retry(
    client: httpx.Client,
    method: str,
    url: str,
    **kwargs: Any,
) -> httpx.Response:
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            resp = client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            last_exc = exc
            if attempt < 2:
                time.sleep(0.5 * (attempt + 1))
                continue
            logger.warning("github.http_error", method=method, url=url, error=str(exc))
            raise ExternalServiceError("GitHub API request failed.") from exc

        if resp.status_code in (502, 503, 504) and attempt < 2:
            time.sleep(0.5 * (attempt + 1))
            continue
        return resp

    raise ExternalServiceError("GitHub API request failed.") from last_exc


class GitHubClient:
    """Configured httpx wrapper for GitHub REST and OAuth endpoints."""

    def __init__(self, app_kind: GithubAppKind = GithubAppKind.CORE) -> None:
        self.app_kind = app_kind
        self.settings = get_settings()
        self.api_base = self.settings.github_api_base_url.rstrip("/")
        self.web_base = self.settings.github_web_base_url.rstrip("/")

    def _headers(self, token: str) -> dict[str, str]:
        return {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def exchange_oauth_code(self, code: str) -> str:
        """Exchange a GitHub OAuth callback code for a user access token (never persisted)."""
        _app_id, _slug, client_id, client_secret, _key = _app_credentials(self.app_kind)
        if not client_id or not client_secret:
            raise ExternalServiceError("GitHub OAuth client credentials are not configured.")
        with external_client(
            base_url=self.web_base,
            headers={"Accept": "application/json"},
            timeout_s=20.0,
        ) as client:
            resp = _request_with_retry(
                client,
                "POST",
                "/login/oauth/access_token",
                json={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "code": code,
                },
            )
        if not resp.is_success:
            raise ExternalServiceError("GitHub OAuth token exchange failed.")
        data = resp.json()
        token = data.get("access_token") if isinstance(data, dict) else None
        if not isinstance(token, str) or not token:
            raise ExternalServiceError("GitHub OAuth response missing access_token.")
        return token

    def list_user_installations(self, user_token: str) -> list[int]:
        """List installation IDs accessible to the OAuth-authenticated user."""
        with external_client(
            base_url=self.api_base,
            headers=self._headers(user_token),
            timeout_s=20.0,
        ) as client:
            resp = _request_with_retry(client, "GET", "/user/installations?per_page=100")
        if not resp.is_success:
            raise ExternalServiceError("Failed to query user GitHub installations.")
        payload = resp.json()
        raw_items = payload.get("installations", []) if isinstance(payload, dict) else []
        ids: list[int] = []
        for item in raw_items:
            if isinstance(item, dict) and isinstance(item.get("id"), int):
                ids.append(item["id"])
        return ids

    def get_installation(self, github_installation_id: int) -> dict[str, Any]:
        """Fetch metadata for an installation using the App JWT."""
        app_jwt = create_app_jwt(self.app_kind)
        with external_client(
            base_url=self.api_base,
            headers=self._headers(app_jwt),
            timeout_s=20.0,
        ) as client:
            resp = _request_with_retry(
                client, "GET", f"/app/installations/{github_installation_id}"
            )
        if not resp.is_success:
            raise ExternalServiceError("Failed to fetch GitHub installation details.")
        data = resp.json()
        if not isinstance(data, dict):
            raise ExternalServiceError("Unexpected GitHub installation payload.")
        return data

    def create_installation_token(
        self,
        github_installation_id: int,
        *,
        repositories: list[str] | None = None,
        permissions: dict[str, str] | None = None,
        redis_client: Redis | None = None,
        cache_read_token: bool = False,
    ) -> str:
        """Mint an installation access token, optionally caching read-only tokens encrypted."""
        cache_key: str | None = None
        if cache_read_token and redis_client is not None:
            repo_key = ",".join(sorted(repositories)) if repositories else "*"
            perm_key = json.dumps(permissions or {}, sort_keys=True)
            cache_key = (
                f"gh:inst_tok:{self.app_kind.value}:{github_installation_id}:{repo_key}:{perm_key}"
            )
            try:
                cached = redis_client.get(cache_key)
                if isinstance(cached, str) and cached:
                    return decrypt_str(cached.encode("ascii"))
            except (RedisError, ValueError):
                pass

        app_jwt = create_app_jwt(self.app_kind)
        body: dict[str, Any] = {}
        if repositories is not None:
            body["repositories"] = repositories
        if permissions is not None:
            body["permissions"] = permissions

        with external_client(
            base_url=self.api_base,
            headers=self._headers(app_jwt),
            timeout_s=20.0,
        ) as client:
            resp = _request_with_retry(
                client,
                "POST",
                f"/app/installations/{github_installation_id}/access_tokens",
                json=body,
            )
        if not resp.is_success:
            raise ExternalServiceError("Failed to create GitHub installation access token.")
        data = resp.json()
        token = data.get("token") if isinstance(data, dict) else None
        if not isinstance(token, str) or not token:
            raise ExternalServiceError("GitHub access_tokens response missing token.")

        if cache_key is not None and redis_client is not None:
            try:
                encrypted = encrypt_str(token).decode("ascii")
                redis_client.set(cache_key, encrypted, ex=_READ_TOKEN_TTL_SECONDS)
            except (RedisError, RuntimeError):
                pass

        return token

    def list_installation_repositories(
        self,
        github_installation_id: int,
        *,
        redis_client: Redis | None = None,
    ) -> list[dict[str, Any]]:
        """List all repositories accessible to an installation across paginated responses."""
        token = self.create_installation_token(
            github_installation_id,
            permissions={"metadata": "read"},
            redis_client=redis_client,
            cache_read_token=True,
        )
        repos: list[dict[str, Any]] = []
        with external_client(
            base_url=self.api_base,
            headers=self._headers(token),
            timeout_s=20.0,
        ) as client:
            for page in range(1, 21):
                resp = _request_with_retry(
                    client,
                    "GET",
                    f"/installation/repositories?per_page=100&page={page}",
                )
                if not resp.is_success:
                    raise ExternalServiceError("Failed to list installation repositories.")
                payload = resp.json()
                batch = payload.get("repositories", []) if isinstance(payload, dict) else []
                if not isinstance(batch, list) or not batch:
                    break
                repos.extend(item for item in batch if isinstance(item, dict))
                if len(batch) < 100:
                    break
        return repos
