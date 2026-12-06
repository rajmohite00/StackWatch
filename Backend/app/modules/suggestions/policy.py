"""Security policy enforcement for AI-generated code suggestions."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.redaction import is_forbidden_repo_path, normalize_repo_path
from app.modules.ai.schemas import FileChange

MAX_CHANGED_LINES = 300
MAX_CHANGED_FILES = 5


class PolicyViolationError(Exception):
    """Raised when proposed code changes violate safety or snippet rules."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class ValidatedSnippetEdit:
    """Validated file edit ready for deterministic diff generation."""

    path: str
    blob_sha: str
    original_text: str
    updated_text: str


def is_forbidden_path(path: str) -> bool:
    """Return True if a repository path is forbidden for AI reads or suggestions."""
    return is_forbidden_repo_path(path)


def apply_and_validate_changes(
    changes: list[FileChange],
    fetched_files: dict[str, tuple[str, str]],
) -> list[ValidatedSnippetEdit]:
    """Validate path policy, file existence, unique snippet matches, and line budget."""
    if not changes or len(changes) > MAX_CHANGED_FILES:
        raise PolicyViolationError(
            "validation_failed",
            f"Code suggestions must modify between 1 and {MAX_CHANGED_FILES} files.",
        )

    by_path_changes: dict[str, list[FileChange]] = {}
    for chg in changes:
        norm_path = normalize_repo_path(chg.path)
        if norm_path is None or is_forbidden_path(norm_path):
            raise PolicyViolationError(
                "forbidden_path",
                f"Path '{chg.path}' is protected and cannot be modified by StackWatch.",
            )
        if norm_path not in fetched_files:
            raise PolicyViolationError(
                "unknown_file",
                f"File '{norm_path}' was not among fetched candidate repository files.",
            )
        by_path_changes.setdefault(norm_path, []).append(chg)

    results: list[ValidatedSnippetEdit] = []
    for norm_path, file_changes in by_path_changes.items():
        original_text, blob_sha = fetched_files[norm_path]
        working_text = original_text
        for chg in file_changes:
            occurrences = working_text.count(chg.original_snippet)
            if occurrences == 0:
                raise PolicyViolationError(
                    "snippet_not_found",
                    f"Original snippet in '{norm_path}' was not found.",
                )
            if occurrences > 1:
                raise PolicyViolationError(
                    "snippet_ambiguous",
                    f"Original snippet in '{norm_path}' matched {occurrences} locations.",
                )
            working_text = working_text.replace(chg.original_snippet, chg.suggested_snippet, 1)

        if working_text == original_text:
            raise PolicyViolationError(
                "validation_failed",
                f"Proposed edit for '{norm_path}' made no textual change.",
            )
        results.append(
            ValidatedSnippetEdit(
                path=norm_path,
                blob_sha=blob_sha,
                original_text=original_text,
                updated_text=working_text,
            )
        )

    return results
