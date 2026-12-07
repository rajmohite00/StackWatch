"""Shared HTML email card renderer with strict escaping and inline CSS for Gmail/Outlook."""

from __future__ import annotations

import html
from collections.abc import Sequence

_TONE_STYLES: dict[str, tuple[str, str, str]] = {
    "critical": ("#fee2e2", "#991b1b", "#dc2626"),
    "resolved": ("#dcfce7", "#166534", "#16a34a"),
    "warning": ("#fef3c7", "#92400e", "#d97706"),
    "info": ("#e0e7ff", "#3730a3", "#4f46e5"),
}


def _safe_http_url(raw_url: str | None) -> str | None:
    if not raw_url:
        return None
    cleaned = raw_url.strip()
    if cleaned.lower().startswith(("http://", "https://")):
        return html.escape(cleaned, quote=True)
    return None


def render_email_html(
    *,
    badge_text: str,
    badge_tone: str = "info",
    title: str,
    intro: str,
    details: Sequence[tuple[str, str]] = (),
    summary_text: str | None = None,
    cta_label: str | None = None,
    cta_url: str | None = None,
    footer_note: str | None = None,
) -> str:
    """Render a clean, dark-mode-friendly, inline-styled SaaS HTML email."""
    badge_bg, badge_fg, btn_bg = _TONE_STYLES.get(badge_tone, _TONE_STYLES["info"])
    escaped_badge = html.escape(badge_text)
    escaped_title = html.escape(title)
    escaped_intro = html.escape(intro)
    safe_url = _safe_http_url(cta_url)

    details_html = ""
    if details:
        rows_html = []
        for label, value in details:
            rows_html.append(
                "<tr>"
                f'<td style="padding:8px 0;color:#64748b;font-size:13px;width:128px;'
                f'vertical-align:top;border-bottom:1px solid #e2e8f0;">{html.escape(label)}</td>'
                f'<td style="padding:8px 0;color:#0f172a;font-size:13px;font-weight:500;'
                f'border-bottom:1px solid #e2e8f0;word-break:break-word;">'
                f"{html.escape(value)}</td>"
                "</tr>"
            )
        details_html = (
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="margin:18px 0 8px 0;border-collapse:collapse;">'
            f"{''.join(rows_html)}"
            "</table>"
        )

    summary_html = ""
    if summary_text and summary_text.strip():
        summary_html = (
            '<div style="margin:16px 0;padding:12px 14px;background-color:#f8fafc;'
            'border-left:3px solid #cbd5e1;border-radius:6px;color:#334155;'
            'font-size:13px;line-height:1.55;">'
            f"{html.escape(summary_text.strip())}"
            "</div>"
        )

    cta_html = ""
    if cta_label and safe_url:
        cta_html = (
            '<div style="margin:24px 0 14px 0;">'
            f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer" '
            f'style="display:inline-block;background-color:{btn_bg};color:#ffffff;'
            "font-size:14px;font-weight:600;text-decoration:none;padding:11px 22px;"
            'border-radius:8px;">'
            f"{html.escape(cta_label)}"
            "</a>"
            "</div>"
            '<p style="margin:0;color:#64748b;font-size:12px;line-height:1.5;'
            'word-break:break-all;">'
            f"Or open this link: <a href=\"{safe_url}\" style=\"color:#4f46e5;\">{safe_url}</a>"
            "</p>"
        )

    footer_html = html.escape(
        footer_note
        or "Sent by StackWatch — Deployment intelligence & synthetic monitoring."
    )

    return (
        "<!DOCTYPE html>"
        '<html lang="en">'
        '<head><meta charset="utf-8"><meta name="viewport" '
        'content="width=device-width,initial-scale=1.0"></head>'
        '<body style="margin:0;padding:0;background-color:#f1f5f9;'
        'font-family:-apple-system,BlinkMacSystemFont,\'Segoe UI\',Roboto,Helvetica,Arial,sans-serif;">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="background-color:#f1f5f9;padding:28px 12px;">'
        '<tr><td align="center">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="max-width:560px;background-color:#ffffff;border:1px solid #e2e8f0;'
        'border-radius:12px;overflow:hidden;">'
        '<tr><td style="background-color:#0f172a;padding:18px 24px;">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr>'
        '<td style="color:#ffffff;font-size:17px;font-weight:700;letter-spacing:-0.02em;">'
        "StackWatch"
        "</td>"
        '<td align="right">'
        f'<span style="display:inline-block;background-color:{badge_bg};color:{badge_fg};'
        "font-size:11px;font-weight:700;padding:4px 10px;border-radius:999px;"
        f'letter-spacing:0.04em;">{escaped_badge}</span>'
        "</td>"
        "</tr></table>"
        "</td></tr>"
        '<tr><td style="padding:26px 24px 22px 24px;">'
        f'<h1 style="margin:0 0 10px 0;color:#0f172a;font-size:19px;font-weight:700;'
        f'line-height:1.35;">{escaped_title}</h1>'
        f'<p style="margin:0 0 14px 0;color:#334155;font-size:14px;line-height:1.6;">'
        f"{escaped_intro}</p>"
        f"{details_html}"
        f"{summary_html}"
        f"{cta_html}"
        "</td></tr>"
        '<tr><td style="padding:14px 24px;background-color:#f8fafc;'
        'border-top:1px solid #e2e8f0;color:#64748b;font-size:12px;line-height:1.5;">'
        f"{footer_html}"
        "</td></tr>"
        "</table>"
        "</td></tr>"
        "</table>"
        "</body>"
        "</html>"
    )
