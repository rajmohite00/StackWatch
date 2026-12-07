"""Unit tests for the pure-Python server-side PDF report renderer."""

from __future__ import annotations

from app.modules.reports.pdf import render_pdf_bytes


def test_render_pdf_bytes_single_and_multipage_valid_pdf14() -> None:
    empty_pdf = render_pdf_bytes(
        project_name="Payments Core",
        report_type="uptime",
        range_start="2026-12-01T00:00:00Z",
        range_end="2026-12-07T00:00:00Z",
        generated_at="2026-12-07T09:00:00Z",
        headers=["date", "monitor_name", "uptime_pct"],
        rows=[],
        summary={"total_monitors": 0, "overall_uptime_pct": None},
    )
    assert empty_pdf.startswith(b"%PDF-1.4\n")
    assert empty_pdf.endswith(b"%%EOF\n")
    assert b"No records found" in empty_pdf
    assert b"/Count 1" in empty_pdf

    # Generate 65 rows to trigger multi-page pagination and test special characters.
    many_rows = [
        {
            "date": f"2026-12-{(i % 28) + 1:02d}",
            "monitor_name": f"API (svc\\#{i})",
            "total_checks": 120,
            "successful_checks": 120,
            "uptime_pct": 100.0,
            "avg_ms": 85,
            "p95_ms": 140,
        }
        for i in range(65)
    ]
    multi_pdf = render_pdf_bytes(
        project_name="Payments (Prod)",
        report_type="uptime",
        range_start="2026-12-01T00:00:00Z",
        range_end="2026-12-07T00:00:00Z",
        generated_at="2026-12-07T09:00:00Z",
        headers=[
            "date",
            "monitor_name",
            "total_checks",
            "successful_checks",
            "uptime_pct",
            "avg_ms",
            "p95_ms",
        ],
        rows=many_rows,
        summary={"total_monitors": 1, "total_checks": 7800, "overall_uptime_pct": 100.0},
    )
    assert multi_pdf.startswith(b"%PDF-1.4\n")
    assert multi_pdf.endswith(b"%%EOF\n")
    assert b"xref\n" in multi_pdf
    assert b"/Type /Pages /Kids [" in multi_pdf
    assert b"/Count 1 >>" not in multi_pdf
    assert b"Page 1 of " in multi_pdf
    assert b"Payments \\(Prod\\)" in multi_pdf


def test_reports_generate_task_is_registered_in_celery_app() -> None:
    import app.workers.tasks  # noqa: F401
    from app.workers.celery_app import celery_app

    assert "reports.generate" in celery_app.tasks
