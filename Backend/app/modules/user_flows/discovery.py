"""Safe, read-only public page flow discovery for User Flow Monitoring.

Strictly performs SSRF-guarded HTTP GET requests only:
- Never submits forms
- Never launches destructive actions or payments
- Never bypasses CAPTCHA or authentication
- Always returns suggestions requiring explicit user approval
"""

from __future__ import annotations

from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.http_client import safe_target_client
from app.core.netguard import resolve_and_check, validate_url
from app.core.redaction import redact_text, strip_url_secrets
from app.modules.user_flows.enums import FlowStepType

_MAX_BYTES = 512_000


class SuggestedFlowStep(BaseModel):
    """Single suggested step returned to the user for review/approval."""

    name: str
    step_type: FlowStepType
    selector: str | None = None
    value: str | None = None
    expected_value: str | None = None


class SuggestedFlowCandidate(BaseModel):
    """Candidate user journey discovered from a public page."""

    name: str
    category: str
    start_path: str
    description: str
    requires_credentials: bool = False
    requires_approval: bool = True
    warning: str | None = None
    steps: list[SuggestedFlowStep] = Field(default_factory=list)


class FlowDiscoveryRequest(BaseModel):
    """Input URL for safe read-only flow discovery."""

    url: str = Field(..., min_length=8, max_length=2048)


class FlowDiscoveryResponse(BaseModel):
    """Discovery results containing candidate flows awaiting user approval."""

    base_url: str
    suggestions: list[SuggestedFlowCandidate]
    warnings: list[str] = Field(default_factory=list)


class _PageHintParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self.has_password_input = False
        self.has_search_input = False
        self.has_form = False
        self.has_captcha_hint = False
        self._current_href: str | None = None
        self._current_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t == "a" and attr_map.get("href"):
            self._current_href = attr_map["href"].strip()
            self._current_text = []
        elif t == "form":
            self.has_form = True
        elif t == "input":
            itype = attr_map.get("type", "").lower()
            name = attr_map.get("name", "").lower()
            placeholder = attr_map.get("placeholder", "").lower()
            if itype == "password":
                self.has_password_input = True
            if itype == "search" or "search" in name or "search" in placeholder:
                self.has_search_input = True
        elif t == "iframe":
            src = attr_map.get("src", "").lower()
            if any(k in src for k in ("recaptcha", "hcaptcha", "turnstile", "captcha")):
                self.has_captcha_hint = True

    def handle_data(self, data: str) -> None:
        if self._current_href is not None:
            self._current_text.append(data.strip())

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._current_href is not None:
            label = " ".join(p for p in self._current_text if p).strip()[:80]
            self.links.append((self._current_href, label))
            self._current_href = None
            self._current_text = []


def analyze_html_for_flows(base_url: str, html: str) -> FlowDiscoveryResponse:
    """Inspect fetched HTML (pure function) and propose safe candidate flows."""
    parser = _PageHintParser()
    parser.feed(html[:_MAX_BYTES])

    parsed_base = urlsplit(base_url)
    origin = f"{parsed_base.scheme}://{parsed_base.netloc}"
    warnings: list[str] = []
    if parser.has_captcha_hint:
        warnings.append(
            "CAPTCHA protection detected. StackWatch will never bypass CAPTCHAs; "
            "exclude protected pages or use a dedicated test environment."
        )

    found_paths: set[str] = set()
    suggestions: list[SuggestedFlowCandidate] = []

    def _same_origin_path(href: str) -> str | None:
        if href.startswith(("#", "mailto:", "tel:", "javascript:")):
            return None
        full = urljoin(origin + "/", href)
        parts = urlsplit(full)
        if f"{parts.scheme}://{parts.netloc}" != origin:
            return None
        return parts.path or "/"

    login_path: str | None = None
    signup_path: str | None = None
    contact_path: str | None = None
    nav_links: list[tuple[str, str]] = []

    for href, label in parser.links:
        path = _same_origin_path(href)
        if not path or path in found_paths:
            continue
        found_paths.add(path)
        lower_path = path.lower()
        lower_label = label.lower()

        if login_path is None and any(k in lower_path or k in lower_label for k in ("login", "sign-in", "signin")):
            login_path = path
        elif signup_path is None and any(k in lower_path or k in lower_label for k in ("signup", "sign-up", "register")):
            signup_path = path
        elif contact_path is None and "contact" in lower_path:
            contact_path = path
        elif path != "/" and len(nav_links) < 3 and label:
            nav_links.append((path, label))

    if login_path or parser.has_password_input:
        path = login_path or "/"
        suggestions.append(
            SuggestedFlowCandidate(
                name="Login Flow",
                category="login",
                start_path=path,
                description="Verify dedicated test credentials can reach the login form and load cleanly.",
                requires_credentials=True,
                warning="Configure dedicated TEST_EMAIL and TEST_PASSWORD secrets before enabling.",
                steps=[
                    SuggestedFlowStep(name="Open login page", step_type=FlowStepType.NAVIGATE, value=path),
                    SuggestedFlowStep(name="Wait for password field", step_type=FlowStepType.WAIT_FOR_ELEMENT, selector="input[type='password']"),
                    SuggestedFlowStep(name="Verify page loaded", step_type=FlowStepType.VERIFY_PAGE_LOADED),
                ],
            )
        )

    if signup_path:
        suggestions.append(
            SuggestedFlowCandidate(
                name="Signup Flow (Safe Check)",
                category="signup",
                start_path=signup_path,
                description=(
                    "Submits an already-registered test email and verifies the 'already exists' "
                    "response — tests the full signup API & DB without creating fake users."
                ),
                requires_credentials=True,
                warning=(
                    "Use an already-registered TEST_EMAIL & TEST_PASSWORD so no junk users are "
                    "created. Update the final text if your site shows a different message."
                ),
                steps=[
                    SuggestedFlowStep(name="Open signup page", step_type=FlowStepType.NAVIGATE, value=signup_path),
                    SuggestedFlowStep(
                        name="Enter existing test email",
                        step_type=FlowStepType.ENTER_TEXT,
                        selector='input[type="email"]',
                        value="{{secret.TEST_EMAIL}}",
                    ),
                    SuggestedFlowStep(
                        name="Enter password",
                        step_type=FlowStepType.ENTER_TEXT,
                        selector='input[type="password"]',
                        value="{{secret.TEST_PASSWORD}}",
                    ),
                    SuggestedFlowStep(
                        name="Submit signup form",
                        step_type=FlowStepType.CLICK,
                        selector='button[type="submit"]',
                    ),
                    SuggestedFlowStep(
                        name="Verify already exists message",
                        step_type=FlowStepType.VERIFY_TEXT,
                        expected_value="already",
                    ),
                ],
            )
        )

    if parser.has_search_input:
        suggestions.append(
            SuggestedFlowCandidate(
                name="Search Flow",
                category="search",
                start_path="/",
                description="Check that the search input is visible and usable.",
                steps=[
                    SuggestedFlowStep(name="Open homepage", step_type=FlowStepType.NAVIGATE, value="/"),
                    SuggestedFlowStep(
                        name="Verify search input",
                        step_type=FlowStepType.VERIFY_ELEMENT_EXISTS,
                        selector="input[type='search'], input[name*='search' i]",
                    ),
                ],
            )
        )

    if contact_path:
        suggestions.append(
            SuggestedFlowCandidate(
                name="Contact Page Flow",
                category="contact",
                start_path=contact_path,
                description="Verify contact page loads (form is NOT auto-submitted).",
                warning="Avoid automating real-world form submissions against production inboxes.",
                steps=[
                    SuggestedFlowStep(name="Open contact page", step_type=FlowStepType.NAVIGATE, value=contact_path),
                    SuggestedFlowStep(name="Verify page loaded", step_type=FlowStepType.VERIFY_PAGE_LOADED),
                ],
            )
        )

    if nav_links:
        first_path, first_label = nav_links[0]
        suggestions.append(
            SuggestedFlowCandidate(
                name="Navigation Flow",
                category="navigation",
                start_path="/",
                description=f"Verify homepage loads and navigates cleanly to '{first_label}'.",
                steps=[
                    SuggestedFlowStep(name="Open homepage", step_type=FlowStepType.NAVIGATE, value="/"),
                    SuggestedFlowStep(name=f"Open {first_label}", step_type=FlowStepType.NAVIGATE, value=first_path),
                    SuggestedFlowStep(name="Verify destination URL", step_type=FlowStepType.VERIFY_URL, expected_value=first_path),
                ],
            )
        )

    if not suggestions:
        suggestions.append(
            SuggestedFlowCandidate(
                name="Homepage Load Check",
                category="navigation",
                start_path="/",
                description="Verify the main page loads cleanly without HTTP errors.",
                steps=[
                    SuggestedFlowStep(name="Open homepage", step_type=FlowStepType.NAVIGATE, value="/"),
                    SuggestedFlowStep(name="Verify page loaded", step_type=FlowStepType.VERIFY_PAGE_LOADED),
                ],
            )
        )

    return FlowDiscoveryResponse(
        base_url=strip_url_secrets(origin),
        suggestions=suggestions,
        warnings=warnings,
    )


def discover_flows_for_url(raw_url: str) -> FlowDiscoveryResponse:
    """Safely fetch a public URL (SSRF-guarded GET with safe redirects) and suggest flows."""
    from app.core.errors import BadRequestError

    settings = get_settings()
    allow_private = settings.check_allow_private_targets
    current_url = raw_url.strip()
    html = ""

    try:
        for _hop in range(4):
            validated = validate_url(current_url, allow_private=allow_private)
            resolved = resolve_and_check(
                validated.url, allow_private=allow_private, dns_timeout_s=3.0
            )
            with safe_target_client(resolved, timeout_s=10.0) as client:
                resp: Any = client.get(validated.url)
                if resp.status_code in (301, 302, 303, 307, 308):
                    location = resp.headers.get("location")
                    if not location:
                        break
                    current_url = urljoin(validated.url, location)
                    continue
                html = (resp.text or "")[:_MAX_BYTES]
                break
    except (BadRequestError, ValueError):
        raise
    except Exception as exc:
        raise BadRequestError(
            code="discovery_fetch_failed",
            message=redact_text(f"Could not fetch website for scanning: {exc}"),
        ) from exc

    return analyze_html_for_flows(redact_text(current_url), html)
