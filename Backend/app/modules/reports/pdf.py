"""Zero-dependency pure-Python PDF 1.4 tabular report renderer."""

from __future__ import annotations

from typing import Any

_PAGE_WIDTH = 792
_PAGE_HEIGHT = 612
_MARGIN_X = 36
_USABLE_WIDTH = _PAGE_WIDTH - (2 * _MARGIN_X)
_ROW_HEIGHT = 16
_BOTTOM_LIMIT = 52


def _pdf_escape(text: str) -> str:
    """Encode text as Latin-1 and escape PDF literal string delimiters."""
    safe = text.encode("latin-1", errors="replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _clip(text: str, max_chars: int) -> str:
    cleaned = " ".join(str(text).split())
    if max_chars <= 3:
        return cleaned[:max_chars]
    if len(cleaned) <= max_chars:
        return cleaned
    return f"{cleaned[: max_chars - 3]}..."


def _format_summary(summary: dict[str, Any]) -> str:
    if not summary:
        return "Summary: no aggregate metrics"
    parts = [f"{k.replace('_', ' ')}: {v if v is not None else '-'}" for k, v in summary.items()]
    return "Summary: " + " | ".join(parts)


def _column_layout(headers: list[str], rows: list[dict[str, Any]]) -> list[tuple[str, float, int]]:
    if not headers:
        return []
    weights: list[int] = []
    for col in headers:
        max_len = len(col)
        for row in rows[:50]:
            max_len = max(max_len, min(len(str(row.get(col, ""))), 36))
        weights.append(max(max_len + 2, 8))
    total_w = float(sum(weights)) or 1.0
    cols: list[tuple[str, float, int]] = []
    x = float(_MARGIN_X)
    for col, w in zip(headers, weights, strict=True):
        col_width = (_USABLE_WIDTH * w) / total_w
        max_chars = max(int((col_width - 8) / 4.8), 6)
        cols.append((col, x, max_chars))
        x += col_width
    return cols


def _draw_text(lines: list[str], *, font: str, size: int, x: float, y: float, text: str) -> None:
    lines.append(f"BT /{font} {size} Tf {x:.1f} {y:.1f} Td ({_pdf_escape(text)}) Tj ET")


def _build_page_streams(
    *,
    title: str,
    subtitle: str,
    summary_text: str,
    headers: list[str],
    rows: list[dict[str, Any]],
) -> list[bytes]:
    cols = _column_layout(headers, rows)
    raw_pages: list[list[str]] = []

    def _start_page(*, continuation: bool) -> tuple[list[str], float]:
        cmds: list[str] = []
        # Header banner
        cmds.append(f"0.09 0.14 0.24 rg {_MARGIN_X} 544 {_USABLE_WIDTH} 36 re f")
        cmds.append("1 1 1 rg")
        banner_title = title if not continuation else f"{title} (continued)"
        _draw_text(cmds, font="F2", size=13, x=_MARGIN_X + 10, y=558, text=_clip(banner_title, 95))
        cmds.append("0.15 0.18 0.24 rg")
        _draw_text(cmds, font="F1", size=9, x=_MARGIN_X, y=528, text=_clip(subtitle, 130))
        y_cursor = 512.0
        if not continuation:
            _draw_text(
                cmds, font="F2", size=9, x=_MARGIN_X, y=y_cursor, text=_clip(summary_text, 130)
            )
            y_cursor -= 18.0

        # Table header bar
        if cols:
            cmds.append(f"0.93 0.95 0.98 rg {_MARGIN_X} {y_cursor - 4:.1f} {_USABLE_WIDTH} 16 re f")
            cmds.append("0.12 0.16 0.22 rg")
            for col_name, col_x, max_chars in cols:
                _draw_text(
                    cmds,
                    font="F2",
                    size=8,
                    x=col_x + 3,
                    y=y_cursor,
                    text=_clip(col_name.replace("_", " ").upper(), max_chars),
                )
            y_cursor -= _ROW_HEIGHT
            cmds.append(
                f"0.80 0.83 0.88 RG 0.5 w {_MARGIN_X} {y_cursor + 12:.1f} m "
                f"{_MARGIN_X + _USABLE_WIDTH} {y_cursor + 12:.1f} l S"
            )
        return cmds, y_cursor

    cmds, y = _start_page(continuation=False)
    if not rows:
        cmds.append("0.35 0.40 0.48 rg")
        _draw_text(
            cmds,
            font="F1",
            size=9,
            x=_MARGIN_X + 4,
            y=y - 4,
            text="No records found for this project and reporting window.",
        )
        raw_pages.append(cmds)
    else:
        for row in rows:
            if y < _BOTTOM_LIMIT:
                raw_pages.append(cmds)
                cmds, y = _start_page(continuation=True)
            cmds.append("0.12 0.14 0.18 rg")
            for col_name, col_x, max_chars in cols:
                val = row.get(col_name)
                display = "-" if val is None or val == "" else str(val)
                _draw_text(
                    cmds,
                    font="F1",
                    size=8,
                    x=col_x + 3,
                    y=y,
                    text=_clip(display, max_chars),
                )
            y -= _ROW_HEIGHT
        raw_pages.append(cmds)

    total_pages = len(raw_pages)
    rendered_streams: list[bytes] = []
    for idx, page_cmds in enumerate(raw_pages, start=1):
        page_cmds.append("0.45 0.50 0.58 rg")
        _draw_text(
            page_cmds,
            font="F1",
            size=8,
            x=_MARGIN_X,
            y=24,
            text=f"StackWatch Report | Page {idx} of {total_pages}",
        )
        rendered_streams.append("\n".join(page_cmds).encode("latin-1", errors="replace"))
    return rendered_streams


def render_pdf_bytes(
    *,
    project_name: str,
    report_type: str,
    range_start: str,
    range_end: str,
    generated_at: str,
    headers: list[str],
    rows: list[dict[str, Any]],
    summary: dict[str, Any],
) -> bytes:
    """Serialize report metadata, summary, and tabular rows into a valid PDF 1.4 document."""
    title = f"StackWatch - {project_name} ({report_type.title()} Report)"
    subtitle = f"Window: {range_start} to {range_end} | Generated: {generated_at}"
    summary_text = _format_summary(summary)
    streams = _build_page_streams(
        title=title,
        subtitle=subtitle,
        summary_text=summary_text,
        headers=headers,
        rows=rows,
    )

    # Object IDs:
    # 1 = Catalog, 2 = Pages, 3 = F1 (Helvetica), 4 = F2 (Helvetica-Bold)
    # Per page i (0-based): page_obj_id = 5 + 2*i, content_obj_id = 6 + 2*i
    objects: dict[int, bytes] = {}
    page_ids: list[int] = []
    for idx, stream_bytes in enumerate(streams):
        page_id = 5 + 2 * idx
        content_id = 6 + 2 * idx
        page_ids.append(page_id)
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_PAGE_WIDTH} {_PAGE_HEIGHT}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        ).encode("ascii")
        objects[content_id] = (
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )

    kids_ref = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = f"<< /Type /Pages /Kids [{kids_ref}] /Count {len(page_ids)} >>".encode("ascii")
    objects[3] = (
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    )
    objects[4] = (
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
    )

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    max_id = max(objects.keys())
    offsets: dict[int, int] = {}
    for obj_id in range(1, max_id + 1):
        offsets[obj_id] = len(out)
        out.extend(f"{obj_id} 0 obj\n".encode("ascii"))
        out.extend(objects[obj_id])
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {max_id + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \r\n")
    for obj_id in range(1, max_id + 1):
        out.extend(f"{offsets[obj_id]:010d} 00000 n \r\n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {max_id + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(out)
