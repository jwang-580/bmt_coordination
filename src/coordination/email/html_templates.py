"""
HTML email templates for the BMT coordination system.

All emails are sent as HTML so they render well in Outlook, Gmail, etc.
"""
from __future__ import annotations

import html


# ── Colour palette ──────────────────────────────────────────────────────────
_TEAL   = "#006D77"
_LTEAL  = "#83C5BE"
_BG     = "#F8FAFB"
_WHITE  = "#FFFFFF"
_BORDER = "#DEE2E6"
_TEXT   = "#212529"
_MUTED  = "#4A5568"
_HEADER_SUB = "#DDF2EF"

_STATUS_COLORS: dict[str, tuple[str, str]] = {
    "proposed":           ("#FFF3CD", "#856404"),
    "requested":          ("#CCE5FF", "#004085"),
    "scheduled":          ("#D1ECF1", "#0C5460"),
    "completed":          ("#D4EDDA", "#155724"),
    "blocked":            ("#F8D7DA", "#721C24"),
    "needs_clarification":("#FFF3CD", "#856404"),
    "wrong_recipient":    ("#F8D7DA", "#721C24"),
    "cancelled":          ("#E2E3E5", "#383D41"),
}

_PRIORITY_COLORS: dict[str, str] = {
    "urgent": "#DC3545",
    "high":   "#FD7E14",
    "medium": "#0D6EFD",
    "low":    "#6C757D",
}


def _e(text: str) -> str:
    """HTML-escape a value."""
    return html.escape(str(text or ""), quote=True)


def _status_badge(status: str) -> str:
    bg, fg = _STATUS_COLORS.get(status, ("#E2E3E5", "#383D41"))
    label = status.replace("_", " ").title()
    return (
        f'<span style="background:{bg};color:{fg};padding:2px 8px;'
        f'border-radius:12px;font-size:11px;font-weight:600;'
        f'white-space:nowrap;">{_e(label)}</span>'
    )


def _priority_dot(priority: str) -> str:
    color = _PRIORITY_COLORS.get(priority, _MUTED)
    label = priority.title()
    return (
        f'<span style="color:{color};font-weight:600;font-size:12px;">'
        f'&#9679; {_e(label)}</span>'
    )


def _wrap(content: str, title: str, subtitle: str = "", header_meta: str = "") -> str:
    """Wrap content in the standard BMT email shell."""
    sub_html = (
        f'<p style="margin:4px 0 0;color:{_HEADER_SUB};font-size:13px;">{_e(subtitle)}</p>'
        if subtitle else ""
    )
    meta_html = (
        f'<p style="margin:6px 0 0;color:{_HEADER_SUB};font-size:12px;">{_e(header_meta)}</p>'
        if header_meta else ""
    )
    return f"""\
<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:0;background:{_BG};font-family:Segoe UI,Arial,sans-serif;color:{_TEXT};">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:{_BG};padding:24px 0;">
    <tr><td align="center">
      <table width="640" cellpadding="0" cellspacing="0"
             style="background:{_WHITE};border-radius:8px;
                    border:1px solid {_BORDER};overflow:hidden;max-width:640px;">
        <!-- Header -->
        <tr>
          <td style="background:{_TEAL};padding:20px 28px;">
            <p style="margin:0;font-size:11px;color:{_LTEAL};letter-spacing:1px;
                      text-transform:uppercase;font-weight:600;">BMT Coordination System</p>
            <h1 style="margin:6px 0 0;font-size:20px;font-weight:700;color:{_WHITE};">{_e(title)}</h1>
            {sub_html}
            {meta_html}
          </td>
        </tr>
        <!-- Body -->
        <tr><td style="padding:24px 28px;">{content}</td></tr>
        <!-- Footer -->
        <tr>
          <td style="background:{_BG};border-top:1px solid {_BORDER};
                     padding:12px 28px;font-size:11px;color:{_MUTED};">
            This is an automated message from the BMT Coordination System. Replies are monitored.
          </td>
        </tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""


# ── Public API ───────────────────────────────────────────────────────────────

def render_snapshot(
    case_id: str,
    revision: int,
    patient_name: str,
    patient_mrn: str,
    sender: str,
    tasks: list[dict],
    donor_type: str = "",
    donor_eval_status: str = "",
    donor_testing_status: str = "",
    current_treatment: str = "",
) -> str:
    """Generate the HTML body for a case snapshot email."""
    pt_label = patient_name or (f"MRN {patient_mrn}" if patient_mrn else "Unknown patient")
    subtitle = f"Case {case_id}  ·  Rev {revision}  ·  MRN {patient_mrn or '—'}"

    # Summary counts
    total = len(tasks)
    done  = sum(1 for t in tasks if t.get("status") == "completed")
    pct   = int(done / total * 100) if total else 0

    # Progress bar
    bar = f"""\
<div style="margin:0 0 20px;">
  <div style="display:flex;justify-content:space-between;margin-bottom:4px;">
    <span style="font-size:13px;color:{_MUTED};">Progress</span>
    <span style="font-size:13px;font-weight:600;">{done}/{total} tasks completed</span>
  </div>
  <div style="background:{_BORDER};border-radius:4px;height:8px;">
    <div style="background:{_TEAL};border-radius:4px;height:8px;width:{pct}%;"></div>
  </div>
</div>"""

    header_meta_parts = [
        f"Donor type: {donor_type or '—'}",
        f"Current treatment: {current_treatment or '—'}",
    ]
    header_meta = "  ·  ".join(header_meta_parts)

    # Task table
    rows = ""
    for t in tasks:
        owner = _e(t.get("owner", "—").replace("_", " ").title())
        due   = _e(t.get("due_date") or "—")
        evidence_list = t.get("evidence", []) or []
        status = t.get("status", "proposed")

        reason  = _e(evidence_list[0]) if evidence_list else "—"
        results = _e(t.get("result") or "") or "—"

        rows += f"""\
<tr>
  <td style="padding:10px 12px;border-bottom:1px solid {_BORDER};font-size:13px;">
    <strong>{_e(t.get("title",""))}</strong>
  </td>
  <td style="padding:10px 12px;border-bottom:1px solid {_BORDER};font-size:13px;
             white-space:nowrap;">{owner}</td>
  <td style="padding:10px 12px;border-bottom:1px solid {_BORDER};white-space:nowrap;">
    {_status_badge(status)}</td>
  <td style="padding:10px 12px;border-bottom:1px solid {_BORDER};font-size:12px;
             color:{_MUTED};">{reason}</td>
  <td style="padding:10px 12px;border-bottom:1px solid {_BORDER};font-size:12px;
             color:{_MUTED};">{results}</td>
  <td style="padding:10px 12px;border-bottom:1px solid {_BORDER};font-size:12px;
             color:{_MUTED};white-space:nowrap;">{due}</td>
</tr>"""


    table = f"""\
<table width="100%" cellpadding="0" cellspacing="0"
       style="border:1px solid {_BORDER};border-radius:6px;border-collapse:collapse;
              margin-bottom:20px;font-family:Segoe UI,Arial,sans-serif;">
  <thead>
    <tr style="background:{_BG};">
      <th style="padding:8px 12px;text-align:left;font-size:11px;color:{_MUTED};
                 text-transform:uppercase;letter-spacing:.5px;border-bottom:1px solid {_BORDER};">Task</th>
      <th style="padding:8px 12px;text-align:left;font-size:11px;color:{_MUTED};
                 text-transform:uppercase;letter-spacing:.5px;border-bottom:1px solid {_BORDER};">Owner</th>
      <th style="padding:8px 12px;text-align:left;font-size:11px;color:{_MUTED};
                 text-transform:uppercase;letter-spacing:.5px;border-bottom:1px solid {_BORDER};">Status</th>
      <th style="padding:8px 12px;text-align:left;font-size:11px;color:{_MUTED};
                 text-transform:uppercase;letter-spacing:.5px;border-bottom:1px solid {_BORDER};">Reason</th>
      <th style="padding:8px 12px;text-align:left;font-size:11px;color:{_MUTED};
                 text-transform:uppercase;letter-spacing:.5px;border-bottom:1px solid {_BORDER};">Results</th>
      <th style="padding:8px 12px;text-align:left;font-size:11px;color:{_MUTED};
                 text-transform:uppercase;letter-spacing:.5px;border-bottom:1px solid {_BORDER};">Due</th>
    </tr>
  </thead>
  <tbody>{rows}</tbody>
</table>"""

    content = bar + table
    return _wrap(content, title=f"Case Status: {pt_label}", subtitle=subtitle, header_meta=header_meta)


def render_task_request(
    case_id: str,
    task_id: str,
    title: str,
    patient_label: str,
    patient_mrn: str,
    context: str = "",
) -> str:
    """Generate the HTML body for an outbound task request email."""
    context_block = ""
    if context:
        context_block = f"""\
<div style="background:{_BG};border-left:4px solid {_LTEAL};padding:12px 16px;
            margin:16px 0;border-radius:0 4px 4px 0;font-size:13px;">
  <strong>Patient context:</strong><br>
  {_e(context)}
</div>"""

    reply_options = "\n".join(
        f'<li style="margin:4px 0;">{_e(opt)}</li>'
        for opt in [
            "scheduled — include appointment date if known",
            "completed — include result or summary",
            "blocked — include reason",
            "needs clarification — include your question",
            "wrong recipient",
        ]
    )

    content = f"""\
<p style="margin:0 0 4px;font-size:13px;color:{_MUTED};">Patient</p>
<p style="margin:0 0 16px;font-size:16px;font-weight:600;">{_e(patient_label or "—")}</p>

<table cellpadding="0" cellspacing="0" style="margin-bottom:20px;">
  <tr>
    <td style="padding:4px 16px 4px 0;font-size:12px;color:{_MUTED};white-space:nowrap;">MRN</td>
    <td style="padding:4px 0;font-size:13px;">{_e(patient_mrn or "—")}</td>
  </tr>
  <tr>
    <td style="padding:4px 16px 4px 0;font-size:12px;color:{_MUTED};white-space:nowrap;">Case ID</td>
    <td style="padding:4px 0;font-size:13px;font-family:monospace;">{_e(case_id)}</td>
  </tr>
  <tr>
    <td style="padding:4px 16px 4px 0;font-size:12px;color:{_MUTED};white-space:nowrap;">Task ID</td>
    <td style="padding:4px 0;font-size:13px;font-family:monospace;">{_e(task_id)}</td>
  </tr>
</table>

<div style="background:{_BG};border:1px solid {_BORDER};border-radius:6px;padding:16px 20px;margin-bottom:20px;">
  <p style="margin:0 0 4px;font-size:11px;color:{_MUTED};text-transform:uppercase;letter-spacing:.5px;">Requested Task</p>
  <p style="margin:0;font-size:16px;font-weight:600;">{_e(title)}</p>
  <p style="margin:6px 0 0;font-size:12px;color:{_MUTED};">Pre-bone marrow transplant workup</p>
</div>

{context_block}

<p style="margin:0 0 8px;font-size:14px;font-weight:600;">Please reply with your status:</p>
<ul style="margin:0 0 20px;padding-left:20px;font-size:13px;">
{reply_options}
</ul>

<div style="background:{_BG};border:1px solid {_BORDER};border-radius:6px;
            padding:12px 16px;font-size:12px;color:{_MUTED};">
  &#128276; <strong>Important:</strong> Please keep the identifiers
  <code style="background:#E8F0FE;padding:1px 4px;border-radius:3px;">[CASE {_e(case_id)}]</code>
  <code style="background:#E8F0FE;padding:1px 4px;border-radius:3px;">[TASK {_e(task_id)}]</code>
  in your reply subject line so the system can route your response automatically.
</div>"""

    return _wrap(content, title=title, subtitle=f"Pre-BMT Workup Request · {patient_label or case_id}")
