"""Deterministic unified diff building, hunk parsing, and SHA-256 hashing."""

from __future__ import annotations

import difflib
import hashlib
import re
from dataclasses import dataclass

from app.modules.ai.enums import Confidence
from app.modules.ai.schemas import FileChange
from app.modules.suggestions.policy import (
    MAX_CHANGED_LINES,
    PolicyViolationError,
    apply_and_validate_changes,
)
from app.modules.suggestions.schemas import DiffHunk, DiffLine, SuggestionFileDiff

_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

_CONFIDENCE_RANK: dict[Confidence, int] = {
    Confidence.LOW: 1,
    Confidence.MEDIUM: 2,
    Confidence.HIGH: 3,
}


@dataclass(frozen=True, slots=True)
class BuiltSuggestionDiff:
    """Validated per-file structured hunks, unified diff string, and SHA-256 digest."""

    files: list[SuggestionFileDiff]
    unified_diff: str
    diff_sha256: str


def clamp_confidence(suggested: Confidence, ceiling: Confidence) -> Confidence:
    """Ensure suggestion confidence never exceeds the parent hypothesis confidence."""
    if _CONFIDENCE_RANK[suggested] <= _CONFIDENCE_RANK[ceiling]:
        return suggested
    return ceiling


def parse_unified_hunks(diff_lines: list[str]) -> tuple[list[DiffHunk], int, int]:
    """Parse difflib unified diff lines into structured hunks plus addition/deletion counts."""
    hunks: list[DiffHunk] = []
    additions = 0
    deletions = 0

    current_hunk: DiffHunk | None = None
    old_cursor = 0
    new_cursor = 0

    for line in diff_lines:
        if line.startswith("--- ") or line.startswith("+++ "):
            continue
        match = _HUNK_RE.match(line)
        if match:
            old_start = int(match.group(1))
            old_count = int(match.group(2) or "1")
            new_start = int(match.group(3))
            new_count = int(match.group(4) or "1")
            current_hunk = DiffHunk(
                old_start=old_start,
                old_lines=old_count,
                new_start=new_start,
                new_lines=new_count,
                lines=[],
            )
            hunks.append(current_hunk)
            old_cursor = old_start
            new_cursor = new_start
            continue

        if current_hunk is None:
            continue

        if line.startswith("+"):
            additions += 1
            current_hunk.lines.append(
                DiffLine(type="add", old_no=None, new_no=new_cursor, text=line[1:])
            )
            new_cursor += 1
        elif line.startswith("-"):
            deletions += 1
            current_hunk.lines.append(
                DiffLine(type="del", old_no=old_cursor, new_no=None, text=line[1:])
            )
            old_cursor += 1
        elif line.startswith(" "):
            current_hunk.lines.append(
                DiffLine(type="context", old_no=old_cursor, new_no=new_cursor, text=line[1:])
            )
            old_cursor += 1
            new_cursor += 1

    return hunks, additions, deletions


def build_suggestion_diff(
    changes: list[FileChange],
    fetched_files: dict[str, tuple[str, str]],
) -> BuiltSuggestionDiff:
    """Validate changes, compute 3-line-context unified diff, hunks, and SHA-256."""
    edits = apply_and_validate_changes(changes, fetched_files)

    file_diffs: list[SuggestionFileDiff] = []
    raw_file_patches: list[str] = []
    total_changed_lines = 0

    for edit in edits:
        orig_lines = edit.original_text.splitlines()
        new_lines = edit.updated_text.splitlines()
        diff_lines = list(
            difflib.unified_diff(
                orig_lines,
                new_lines,
                fromfile=f"a/{edit.path}",
                tofile=f"b/{edit.path}",
                n=3,
                lineterm="",
            )
        )
        hunks, additions, deletions = parse_unified_hunks(diff_lines)
        total_changed_lines += additions + deletions
        if total_changed_lines > MAX_CHANGED_LINES:
            raise PolicyViolationError(
                "too_large",
                (
                    f"Total changed lines ({total_changed_lines}) exceeds the "
                    f"{MAX_CHANGED_LINES} line limit."
                ),
            )

        file_diffs.append(
            SuggestionFileDiff(
                path=edit.path,
                original_content_sha=edit.blob_sha,
                additions=additions,
                deletions=deletions,
                hunks=hunks,
            )
        )
        raw_file_patches.append("\n".join(diff_lines))

    unified_diff = "\n".join(raw_file_patches)
    if unified_diff and not unified_diff.endswith("\n"):
        unified_diff += "\n"
    diff_sha256 = hashlib.sha256(unified_diff.encode("utf-8")).hexdigest()

    return BuiltSuggestionDiff(
        files=file_diffs,
        unified_diff=unified_diff,
        diff_sha256=diff_sha256,
    )


def apply_file_diff_hunks(original_text: str, file_diff: SuggestionFileDiff) -> str:
    """Reconstruct updated file text by applying stored diff hunks to original_text."""
    had_trailing_nl = original_text.endswith("\n")
    orig_lines = original_text.splitlines()
    out_lines: list[str] = []
    cursor = 1  # 1-based line number matching DiffHunk.old_start

    for hunk in file_diff.hunks:
        while cursor < hunk.old_start and cursor <= len(orig_lines):
            out_lines.append(orig_lines[cursor - 1])
            cursor += 1
        for line in hunk.lines:
            if line.type == "context":
                if cursor <= len(orig_lines):
                    out_lines.append(orig_lines[cursor - 1])
                else:
                    out_lines.append(line.text)
                cursor += 1
            elif line.type == "del":
                cursor += 1
            elif line.type == "add":
                out_lines.append(line.text)

    while cursor <= len(orig_lines):
        out_lines.append(orig_lines[cursor - 1])
        cursor += 1

    rebuilt = "\n".join(out_lines)
    if had_trailing_nl and rebuilt and not rebuilt.endswith("\n"):
        rebuilt += "\n"
    return rebuilt
