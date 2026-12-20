"""Enums for User Flow Monitoring."""

from __future__ import annotations

from enum import StrEnum


class FlowStepType(StrEnum):
    """Supported user flow step action and assertion types."""

    NAVIGATE = "navigate"
    CLICK = "click"
    ENTER_TEXT = "enter_text"
    SELECT_OPTION = "select_option"
    WAIT_FOR_ELEMENT = "wait_for_element"
    VERIFY_ELEMENT_EXISTS = "verify_element_exists"
    VERIFY_TEXT = "verify_text"
    VERIFY_URL = "verify_url"
    VERIFY_PAGE_LOADED = "verify_page_loaded"


class FlowStatus(StrEnum):
    """Administrative scheduling status of a user flow."""

    ACTIVE = "active"
    PAUSED = "paused"


class FlowRunStatus(StrEnum):
    """Lifecycle status of a single flow execution."""

    QUEUED = "queued"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"


class FlowStepStatus(StrEnum):
    """Execution status of a single step within a flow run."""

    PENDING = "pending"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"


class FlowTriggerType(StrEnum):
    """How a flow execution was initiated."""

    MANUAL = "manual"
    SCHEDULED = "scheduled"
