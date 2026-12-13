"""GitHub REST API client, App JWT signing, OAuth exchange, and token caching."""

from __future__ import annotations

import base64
import json
import time
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import jwt
import structlog
from redis import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.crypto import decrypt_str, encrypt_str
from app.core.errors import ExternalServiceError
from app.core.http_client import external_client
from app.core.redaction import is_forbidden_repo_path, normalize_repo_path
from app.modules.github.enums import GithubAppKind

logger = structlog.get_logger(__name__)

_READ_TOKEN_TTL_SECONDS = 50 * 60


# Render "Secret Files" are mounted read-only at /etc/secrets/<file name>.
_SECRET_FILES_DIR = Path("/etc/secrets")


@lru_cache(maxsize=4)
def _load_private_key(path_str: str) -> str:
    """Read the GitHub App PEM from the configured path, else from Render Secret Files.

    The key is never committed (.secrets/ is git-ignored), so on Render it must be
    uploaded as a Secret File named like the configured file (e.g. github_core.pem).
    """
    path = Path(path_str)
    candidates = [path, _SECRET_FILES_DIR / path.name]
    for candidate in candidates:
        if candidate.is_file():
            raw = candidate.read_text(encoding="utf-8").strip()
            return _normalize_pem(raw)
    logger.warning(
        "github.private_key_missing",
        looked_in=[str(c) for c in candidates],
    )
    raise ExternalServiceError("GitHub App private key is not configured.")


def _normalize_pem(raw: str) -> str:
    """Ensure PEM header/footer have proper newlines even if pasted on one line."""
    text = raw.replace("\\n", "\n").strip()
    for kind in ("RSA PRIVATE KEY", "PRIVATE KEY"):
        begin = f"-----BEGIN {kind}-----"
        end = f"-----END {kind}-----"
        if begin in text and end in text:
            body = text.split(begin, 1)[1].split(end, 1)[0]
            compact = "".join(body.split())
            lines = [compact[i : i + 64] for i in range(0, len(compact), 64)]
            return f"{begin}\n" + "\n".join(lines) + f"\n{end}\n"
    return text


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

    def purge_cached_read_tokens(
        self,
        redis_client: Redis | None,
        github_installation_id: int,
        repo_full_name: str,
    ) -> int:
        """Delete cached narrowed read tokens for a repository immediately on revocation."""
        if redis_client is None:
            return 0
        repo_short = repo_full_name.split("/")[-1]
        candidate_repos = {repo_short, repo_full_name, "*"}
        candidate_perms = (
            {"contents": "read"},
            {"metadata": "read", "contents": "read"},
            {"metadata": "read"},
        )
        keys_to_delete: list[str] = []
        for r_key in candidate_repos:
            for perm in candidate_perms:
                perm_key = json.dumps(perm, sort_keys=True)
                keys_to_delete.append(
                    f"gh:inst_tok:{self.app_kind.value}:{github_installation_id}:{r_key}:{perm_key}"
                )
        removed = 0
        try:
            if hasattr(redis_client, "scan_iter"):
                pattern = f"gh:inst_tok:{self.app_kind.value}:{github_installation_id}:*"
                for matched_key in redis_client.scan_iter(match=pattern):
                    if isinstance(matched_key, str) and (
                        f":{repo_short}:" in matched_key or f":{repo_full_name}:" in matched_key
                    ):
                        keys_to_delete.append(matched_key)
            if keys_to_delete:
                removed = int(redis_client.delete(*set(keys_to_delete)))
        except RedisError:
            return 0
        return removed

    def _read_token_for_repo(
        self,
        github_installation_id: int,
        full_name: str,
        *,
        redis_client: Redis | None = None,
    ) -> str:
        repo_short = full_name.split("/")[-1]
        return self.create_installation_token(
            github_installation_id,
            repositories=[repo_short],
            permissions={"contents": "read"},
            redis_client=redis_client,
            cache_read_token=True,
        )

    def compare_commits(
        self,
        github_installation_id: int,
        full_name: str,
        base_sha: str,
        head_sha: str,
        *,
        redis_client: Redis | None = None,
    ) -> dict[str, Any]:
        """Compare two commits via GET /repos/{full_name}/compare/{base}...{head}."""
        token = self._read_token_for_repo(
            github_installation_id, full_name, redis_client=redis_client
        )
        base_q = quote(base_sha, safe="")
        head_q = quote(head_sha, safe="")
        with external_client(
            base_url=self.api_base,
            headers=self._headers(token),
            timeout_s=20.0,
        ) as client:
            resp = _request_with_retry(
                client,
                "GET",
                f"/repos/{full_name}/compare/{base_q}...{head_q}",
            )
        if resp.status_code == 404:
            return {"files": [], "commits": []}
        if not resp.is_success:
            raise ExternalServiceError("Failed to compare repository commits.")
        data = resp.json()
        return data if isinstance(data, dict) else {"files": [], "commits": []}

    def get_file_content(
        self,
        github_installation_id: int,
        full_name: str,
        path: str,
        ref: str,
        *,
        redis_client: Redis | None = None,
        max_bytes: int = 102_400,
    ) -> tuple[str, str] | None:
        """Fetch UTF-8 file text and blob SHA at ref, skipping forbidden or oversized files."""
        norm_path = normalize_repo_path(path)
        if norm_path is None or is_forbidden_repo_path(norm_path):
            return None

        token = self._read_token_for_repo(
            github_installation_id, full_name, redis_client=redis_client
        )
        encoded_path = quote(norm_path, safe="/")
        encoded_ref = quote(ref, safe="")
        with external_client(
            base_url=self.api_base,
            headers=self._headers(token),
            timeout_s=20.0,
        ) as client:
            resp = _request_with_retry(
                client,
                "GET",
                f"/repos/{full_name}/contents/{encoded_path}?ref={encoded_ref}",
            )
        if resp.status_code == 404:
            return None
        if not resp.is_success:
            raise ExternalServiceError(f"Failed to fetch file content for '{norm_path}'.")

        data = resp.json()
        if not isinstance(data, dict) or data.get("type") != "file":
            return None
        raw_size = int(data.get("size") or 0)
        if raw_size > max_bytes:
            return None
        encoded_content = data.get("content")
        if not isinstance(encoded_content, str):
            return None
        try:
            raw_bytes = base64.b64decode(encoded_content.encode("ascii"), validate=False)
        except (ValueError, UnicodeEncodeError):
            return None
        if len(raw_bytes) > max_bytes:
            return None
        try:
            text_content = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return None
        return text_content, str(data.get("sha") or "")

    def get_branch_head_sha(
        self,
        github_installation_id: int,
        full_name: str,
        branch: str,
        *,
        redis_client: Redis | None = None,
    ) -> str:
        """Fetch the current HEAD commit SHA of a branch."""
        token = self._read_token_for_repo(
            github_installation_id, full_name, redis_client=redis_client
        )
        with external_client(
            base_url=self.api_base,
            headers=self._headers(token),
            timeout_s=20.0,
        ) as client:
            resp = _request_with_retry(
                client,
                "GET",
                f"/repos/{full_name}/branches/{quote(branch, safe='')}",
            )
        if not resp.is_success:
            raise ExternalServiceError(f"Failed to fetch branch '{branch}' head SHA.")
        data = resp.json()
        commit = data.get("commit") if isinstance(data, dict) else None
        sha = commit.get("sha") if isinstance(commit, dict) else None
        if not isinstance(sha, str) or len(sha) < 7:
            raise ExternalServiceError(f"Branch '{branch}' payload missing commit SHA.")
        return sha

    def mint_write_token(self, github_installation_id: int, full_name: str) -> str:
        """Mint an uncached write-scoped installation token restricted to one repository."""
        repo_short = full_name.split("/")[-1]
        return self.create_installation_token(
            github_installation_id,
            repositories=[repo_short],
            permissions={"contents": "write", "pull_requests": "write"},
            redis_client=None,
            cache_read_token=False,
        )

    def _request_json(
        self,
        token: str,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        allow_404: bool = False,
    ) -> dict[str, Any] | list[Any] | None:
        with external_client(
            base_url=self.api_base,
            headers=self._headers(token),
            timeout_s=20.0,
        ) as client:
            resp = _request_with_retry(client, method, path, json=json_body)
        if allow_404 and resp.status_code == 404:
            return None
        if not resp.is_success:
            raise ExternalServiceError(
                f"GitHub API {method} {path} failed with HTTP {resp.status_code}."
            )
        return resp.json()  # type: ignore[no-any-return]

    def get_git_ref(self, token: str, full_name: str, branch: str) -> dict[str, Any] | None:
        """Return Git ref payload for heads/<branch> or None if absent."""
        data = self._request_json(
            token,
            "GET",
            f"/repos/{full_name}/git/ref/heads/{quote(branch, safe='/')}",
            allow_404=True,
        )
        return data if isinstance(data, dict) else None

    def create_branch_ref(self, token: str, full_name: str, branch: str, sha: str) -> str:
        """Create refs/heads/<branch> pointing to sha and return object sha."""
        data = self._request_json(
            token,
            "POST",
            f"/repos/{full_name}/git/refs",
            json_body={"ref": f"refs/heads/{branch}", "sha": sha},
        )
        obj = data.get("object") if isinstance(data, dict) else None
        return str(obj.get("sha") if isinstance(obj, dict) else sha)

    def get_git_commit(self, token: str, full_name: str, commit_sha: str) -> dict[str, Any]:
        """Fetch Git commit metadata including tree SHA and commit message."""
        data = self._request_json(
            token,
            "GET",
            f"/repos/{full_name}/git/commits/{quote(commit_sha, safe='')}",
        )
        if not isinstance(data, dict):
            raise ExternalServiceError("Unexpected GitHub commit payload.")
        return data

    def create_blob(self, token: str, full_name: str, content: str) -> str:
        """Create a UTF-8 Git blob and return its SHA."""
        data = self._request_json(
            token,
            "POST",
            f"/repos/{full_name}/git/blobs",
            json_body={"content": content, "encoding": "utf-8"},
        )
        if not isinstance(data, dict) or not isinstance(data.get("sha"), str):
            raise ExternalServiceError("GitHub blob creation missing SHA.")
        return str(data["sha"])

    def create_tree(
        self,
        token: str,
        full_name: str,
        *,
        base_tree_sha: str,
        entries: list[dict[str, str]],
    ) -> str:
        """Create a Git tree layered atop base_tree_sha and return its SHA."""
        data = self._request_json(
            token,
            "POST",
            f"/repos/{full_name}/git/trees",
            json_body={"base_tree": base_tree_sha, "tree": entries},
        )
        if not isinstance(data, dict) or not isinstance(data.get("sha"), str):
            raise ExternalServiceError("GitHub tree creation missing SHA.")
        return str(data["sha"])

    def create_commit(
        self,
        token: str,
        full_name: str,
        *,
        message: str,
        tree_sha: str,
        parents: list[str],
    ) -> str:
        """Create a Git commit object and return its SHA."""
        data = self._request_json(
            token,
            "POST",
            f"/repos/{full_name}/git/commits",
            json_body={"message": message, "tree": tree_sha, "parents": parents},
        )
        if not isinstance(data, dict) or not isinstance(data.get("sha"), str):
            raise ExternalServiceError("GitHub commit creation missing SHA.")
        return str(data["sha"])

    def update_branch_ref(
        self,
        token: str,
        full_name: str,
        branch: str,
        commit_sha: str,
    ) -> str:
        """Fast-forward refs/heads/<branch> to commit_sha."""
        data = self._request_json(
            token,
            "PATCH",
            f"/repos/{full_name}/git/refs/heads/{quote(branch, safe='/')}",
            json_body={"sha": commit_sha, "force": False},
        )
        obj = data.get("object") if isinstance(data, dict) else None
        return str(obj.get("sha") if isinstance(obj, dict) else commit_sha)

    def list_pull_requests(
        self,
        token: str,
        full_name: str,
        *,
        head_branch: str,
    ) -> list[dict[str, Any]]:
        """List PRs matching <owner>:<head_branch> across all states."""
        owner = full_name.split("/")[0]
        head_param = quote(f"{owner}:{head_branch}", safe=":")
        data = self._request_json(
            token,
            "GET",
            f"/repos/{full_name}/pulls?head={head_param}&state=all",
        )
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

    def create_pull_request(
        self,
        token: str,
        full_name: str,
        *,
        title: str,
        head: str,
        base: str,
        body: str,
    ) -> dict[str, Any]:
        """Create a draft pull request. Always sends draft=True."""
        data = self._request_json(
            token,
            "POST",
            f"/repos/{full_name}/pulls",
            json_body={
                "title": title,
                "head": head,
                "base": base,
                "body": body,
                "draft": True,
            },
        )
        if not isinstance(data, dict) or not isinstance(data.get("number"), int):
            raise ExternalServiceError("GitHub PR creation payload invalid.")
        return data
