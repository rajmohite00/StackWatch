"""Lightweight FastAPI stub emulating GitHub App OAuth and REST APIs for E2E tests."""

from __future__ import annotations

import base64
import os
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status

app = FastAPI(title="StackWatch GitHub Stub", version="0.1.0")

_DEFAULT_REPOS: list[dict[str, Any]] = [
    {
        "id": 9001001,
        "full_name": "acme/checkout-api",
        "default_branch": "main",
        "private": False,
        "html_url": "https://github.com/acme/checkout-api",
        "archived": False,
    },
    {
        "id": 9001002,
        "full_name": "acme/web-storefront",
        "default_branch": "main",
        "private": True,
        "html_url": "https://github.com/acme/web-storefront",
        "archived": False,
    },
]

_INSTALLATIONS: dict[int, dict[str, Any]] = {
    777001: {
        "id": 777001,
        "account": {"id": 5001, "login": "acme", "type": "Organization"},
        "repository_selection": "selected",
        "permissions": {"metadata": "read", "deployments": "read", "actions": "read"},
    },
    777002: {
        "id": 777002,
        "account": {"id": 5001, "login": "acme", "type": "Organization"},
        "repository_selection": "selected",
        "permissions": {"metadata": "read", "contents": "write", "pull_requests": "write"},
    },
}


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.post("/login/oauth/access_token")
async def exchange_oauth_token(request: Request) -> dict[str, str]:
    body = await request.json()
    code = body.get("code")
    if not code or code == "bad_code":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid code")
    return {"access_token": f"ghu_stub_{code}", "token_type": "bearer"}


@app.get("/user/installations")
def list_user_installations(request: Request) -> dict[str, Any]:
    auth = request.headers.get("Authorization", "")
    if "unauthorized" in auth:
        return {"total_count": 0, "installations": []}
    return {
        "total_count": len(_INSTALLATIONS),
        "installations": list(_INSTALLATIONS.values()),
    }


@app.get("/app/installations/{installation_id}")
def get_installation(installation_id: int) -> dict[str, Any]:
    inst = _INSTALLATIONS.get(installation_id)
    if inst is None:
        raise HTTPException(status_code=404, detail="Installation not found")
    return inst


@app.post("/app/installations/{installation_id}/access_tokens")
def create_installation_access_token(installation_id: int) -> dict[str, Any]:
    if installation_id not in _INSTALLATIONS:
        raise HTTPException(status_code=404, detail="Installation not found")
    return {
        "token": f"ghs_stub_{installation_id}",
        "expires_at": "2099-01-01T00:00:00Z",
    }


@app.get("/installation/repositories")
def list_installation_repositories() -> dict[str, Any]:
    return {
        "total_count": len(_DEFAULT_REPOS),
        "repositories": _DEFAULT_REPOS,
    }


_STUB_FILES: dict[str, str] = {
    "src/checkout.py": (
        "def process_payment(order_id: str, timeout_ms: int = 200) -> dict[str, str]:\n"
        "    # Simulated checkout handler\n"
        "    if timeout_ms < 500:\n"
        "        raise TimeoutError('gateway timeout')\n"
        "    return {'order_id': order_id, 'status': 'ok'}\n"
    ),
}


@app.get("/repos/{owner}/{repo}/branches/{branch}")
def get_branch(owner: str, repo: str, branch: str) -> dict[str, Any]:
    _ = (owner, repo)
    return {
        "name": branch,
        "commit": {"sha": "b" * 40},
    }


@app.get("/repos/{owner}/{repo}/compare/{base_head}")
def compare_commits(owner: str, repo: str, base_head: str) -> dict[str, Any]:
    _ = (owner, repo, base_head)
    return {
        "status": "ahead",
        "files": [
            {
                "filename": "src/checkout.py",
                "status": "modified",
                "additions": 2,
                "deletions": 1,
                "patch": "@@ -1,4 +1,4 @@\n-    if timeout_ms < 50:\n+    if timeout_ms < 500:",
            }
        ],
    }


@app.get("/repos/{owner}/{repo}/contents/{file_path:path}")
def get_contents(owner: str, repo: str, file_path: str, ref: str = "main") -> dict[str, Any]:
    _ = (owner, repo, ref)
    content = _STUB_FILES.get(file_path)
    if content is None:
        raise HTTPException(status_code=404, detail="Not found")
    encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")
    return {
        "type": "file",
        "path": file_path,
        "sha": "c" * 40,
        "size": len(content.encode("utf-8")),
        "encoding": "base64",
        "content": encoded,
    }


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("GITHUB_STUB_PORT", "8010"))
    uvicorn.run(app, host="127.0.0.1", port=port)
