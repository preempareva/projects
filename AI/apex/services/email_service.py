"""Centralized email service for Apex.

Two SMTP modes:
  - No-auth relay (port 25, e.g. internal company SMTP):
      SMTP_HOST set, SMTP_USER / SMTP_PASS empty
  - Authenticated SMTP (Gmail, SES, Outlook, etc.):
      SMTP_HOST + SMTP_USER + SMTP_PASS set

Required env vars:
    SMTP_HOST   — SMTP server hostname  (e.g. smtp.gmail.com)
    SMTP_PORT   — SMTP port             (25 = relay, 587 = STARTTLS, 465 = SSL)
    SMTP_FROM   — sender address        (e.g. apex@rptechindia.com)
    SMTP_USER   — (optional) login username
    SMTP_PASS   — (optional) login password
    APP_BASE_URL — public base URL for links (e.g. https://apex.rptechindia.com)
"""
from __future__ import annotations

import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

logger = logging.getLogger("apex.email")

# ── helpers ──────────────────────────────────────────────────────────────────

def _cfg():
    return {
        "host":      os.getenv("SMTP_HOST", ""),
        "port":      int(os.getenv("SMTP_PORT", "587")),
        "from_addr": os.getenv("SMTP_FROM", os.getenv("SMTP_USER", "apex@rptechindia.com")),
        "user":      os.getenv("SMTP_USER", ""),
        "passwd":    os.getenv("SMTP_PASS", ""),
    }


def send_email(to: str | list[str], subject: str, html_body: str, text_body: str = "") -> bool:
    """Send an email. Returns True on success, False on failure (never raises)."""
    cfg = _cfg()
    if not cfg["host"]:
        logger.warning("[Email] SMTP_HOST not configured — skipping %r", subject)
        return False

    recipients = [to] if isinstance(to, str) else list(to)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = cfg["from_addr"]
    msg["To"]      = ", ".join(recipients)

    if text_body:
        msg.attach(MIMEText(text_body, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    try:
        port = cfg["port"]
        if port == 465:
            # SSL
            with smtplib.SMTP_SSL(cfg["host"], port, timeout=15) as srv:
                if cfg["user"] and cfg["passwd"]:
                    srv.login(cfg["user"], cfg["passwd"])
                srv.sendmail(cfg["from_addr"], recipients, msg.as_string())
        else:
            # plain / STARTTLS
            with smtplib.SMTP(cfg["host"], port, timeout=15) as srv:
                srv.ehlo()
                if cfg["user"] and cfg["passwd"]:
                    srv.starttls()
                    srv.login(cfg["user"], cfg["passwd"])
                srv.sendmail(cfg["from_addr"], recipients, msg.as_string())

        logger.info("[Email] Sent %r → %s", subject, recipients)
        return True
    except Exception as exc:
        logger.error("[Email] Failed %r → %s: %s", subject, recipients, exc)
        return False


# ── templates ─────────────────────────────────────────────────────────────────

def _base_html(title: str, content: str) -> str:
    return f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><title>{title}</title></head>
<body style="margin:0;padding:0;background:#f0f2f5;font-family:Arial,sans-serif">
  <table width="100%" cellpadding="0" cellspacing="0" style="padding:40px 20px">
    <tr><td align="center">
      <table width="540" cellpadding="0" cellspacing="0"
             style="background:#fff;border-radius:12px;overflow:hidden;box-shadow:0 2px 12px rgba(0,0,0,.08)">
        <tr><td style="background:linear-gradient(135deg,#2d1b69 0%,#7c3aed 100%);padding:28px 36px">
          <div style="color:#fff;font-size:22px;font-weight:700;letter-spacing:-0.5px">Apex</div>
          <div style="color:rgba(255,255,255,.7);font-size:12px;margin-top:2px">Sales Intelligence</div>
        </td></tr>
        <tr><td style="padding:32px 36px;color:#1a1a2e">
          {content}
        </td></tr>
        <tr><td style="padding:20px 36px;background:#f8f9fa;border-top:1px solid #e9ecef">
          <p style="margin:0;color:#888;font-size:11px">
            This is an automated message from Apex — RP Tech India.<br>
            Please do not reply to this email.
          </p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""


# ── OTP email ─────────────────────────────────────────────────────────────────

def send_otp_email(to_email: str, otp: str, purpose: str = "signup") -> bool:
    label = "Signup Verification" if purpose == "signup" else "Login Verification"
    content = f"""
      <h2 style="margin:0 0 8px;color:#2d1b69;font-size:20px">{label} Code</h2>
      <p style="margin:0 0 24px;color:#555;font-size:14px">
        Use the code below to verify your email address. It expires in <b>5 minutes</b>.
      </p>
      <div style="text-align:center;margin:24px 0">
        <div style="display:inline-block;background:#f3f0ff;border:2px solid #7c3aed;
                    border-radius:12px;padding:18px 40px;font-size:36px;font-weight:700;
                    letter-spacing:10px;color:#2d1b69;font-family:monospace">
          {otp}
        </div>
      </div>
      <p style="margin:20px 0 0;color:#888;font-size:12px;text-align:center">
        If you didn't request this, ignore this email.
      </p>"""
    return send_email(
        to=to_email,
        subject=f"[Apex] Your verification code: {otp}",
        html_body=_base_html(label, content),
        text_body=f"Your Apex {label} code is: {otp}\nIt expires in 5 minutes.",
    )


# ── Set-password (approval) email ─────────────────────────────────────────────

def send_set_password_email(to_email: str, full_name: str, set_password_url: str) -> bool:
    base_url = os.getenv("APP_BASE_URL", "").rstrip("/")
    full_url = set_password_url if set_password_url.startswith("http") else (base_url + set_password_url if base_url else set_password_url)
    content = f"""
      <h2 style="margin:0 0 8px;color:#2d1b69;font-size:20px">Your account has been approved!</h2>
      <p style="margin:0 0 24px;color:#555;font-size:14px">
        Hi <b>{full_name}</b>, your Apex account request has been reviewed and approved by the admin.
        Click the button below to set your password and activate your account.
      </p>
      <div style="text-align:center;margin:28px 0">
        <a href="{full_url}"
           style="display:inline-block;background:linear-gradient(135deg,#2d1b69,#7c3aed);
                  color:#fff;text-decoration:none;padding:14px 32px;border-radius:8px;
                  font-weight:600;font-size:15px;letter-spacing:0.3px">
          Set My Password →
        </a>
      </div>
      <p style="margin:20px 0 0;color:#888;font-size:12px;text-align:center">
        This link expires in <b>24 hours</b>.<br>
        If you can't click the button, copy this URL:<br>
        <span style="word-break:break-all;color:#7c3aed">{full_url}</span>
      </p>"""
    return send_email(
        to=to_email,
        subject="[Apex] Your account is approved — set your password",
        html_body=_base_html("Account Approved", content),
        text_body=(
            f"Hi {full_name}, your Apex account has been approved.\n"
            f"Set your password here: {full_url}\n"
            f"This link expires in 24 hours."
        ),
    )


# ── Rejection email ────────────────────────────────────────────────────────────

def send_rejection_email(to_email: str, full_name: str, reason: str = "") -> bool:
    reason_html = f"<p style='color:#555;font-size:14px'><b>Reason:</b> {reason}</p>" if reason else ""
    content = f"""
      <h2 style="margin:0 0 8px;color:#dc2626;font-size:20px">Account Request Not Approved</h2>
      <p style="margin:0 0 16px;color:#555;font-size:14px">
        Hi <b>{full_name}</b>, unfortunately your Apex account request could not be approved at this time.
      </p>
      {reason_html}
      <p style="color:#888;font-size:13px">
        If you believe this is a mistake, please contact your system administrator.
      </p>"""
    return send_email(
        to=to_email,
        subject="[Apex] Account request update",
        html_body=_base_html("Account Request", content),
        text_body=f"Hi {full_name}, your Apex account request was not approved. {reason}",
    )
