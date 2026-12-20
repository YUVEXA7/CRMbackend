import html
import logging
from typing import Literal, Protocol

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)


class EmailClient(Protocol):
    @property
    def is_configured(self) -> bool: ...

    async def send_otp_email(
        self,
        *,
        to_email: str,
        full_name: str,
        otp_code: str,
        purpose: Literal["activation", "recovery"],
    ) -> bool: ...

    async def send_welcome_email(
        self,
        *,
        to_email: str,
        full_name: str,
        employee_code: str,
        department: str,
        designation: str,
    ) -> bool: ...

    async def send_notification_email(
        self,
        *,
        to_email: str,
        full_name: str,
        subject: str,
        heading: str,
        badge_label: str,
        summary: str,
        details: list[tuple[str, str]] | None = None,
        action_hint: str = "Open the YUVEXA mobile app to review the details.",
    ) -> bool: ...


class ResendEmailClient:
    """Transactional email sender backed by the Resend HTTP API."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = (settings.RESEND_API_KEY or "").strip()
        self._from_email = settings.RESEND_FROM_EMAIL.strip()
        self._base_url = settings.RESEND_API_BASE_URL.rstrip("/")
        self._logo_url = settings.BRAND_LOGO_URL.strip()
        self._transport = transport

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key and self._from_email)

    def _render_email_shell(
        self,
        *,
        heading: str,
        body_html: str,
        footer_text: str,
    ) -> str:
        safe_logo = html.escape(self._logo_url, quote=True)
        logo_cell = (
            f'<td width="44" style="vertical-align:middle;">'
            f'<img src="{safe_logo}" width="36" height="36" alt="YUVEXA" '
            'style="display:block;width:36px;height:36px;border-radius:50%;border:0;">'
            "</td>"
            if safe_logo
            else ""
        )
        return (
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="background-color:#F6F1E7;padding:32px 16px;'
            "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,"
            'sans-serif;">'
            '<tr><td align="center">'
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="max-width:520px;background-color:#FAF7F2;border:1px solid #E7DED2;'
            'border-radius:16px;overflow:hidden;">'
            '<tr><td style="background-color:#211812;padding:18px 28px;">'
            '<table role="presentation" cellspacing="0" cellpadding="0"><tr>'
            f"{logo_cell}"
            '<td style="vertical-align:middle;">'
            '<div style="color:#F6F1E7;font-size:15px;font-weight:800;letter-spacing:1.4px;">'
            "YUVEXA</div>"
            '<div style="color:#B7ABA0;font-size:12px;">Employee Workspace</div>'
            "</td></tr></table></td></tr>"
            '<tr><td style="padding:28px;color:#211812;">'
            f'<h2 style="margin:0 0 10px;font-size:20px;color:#211812;">{heading}</h2>'
            f"{body_html}"
            "</td></tr>"
            f'<tr><td style="padding:16px 28px;border-top:1px solid #E7DED2;font-size:12px;'
            f'color:#81776F;">{html.escape(footer_text)}</td></tr>'
            "</table></td></tr></table>"
        )

    async def _send_email(
        self,
        *,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str,
    ) -> bool:
        if not self.is_configured:
            return False

        url = f"{self._base_url}/emails"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "from": self._from_email,
            "to": [to_email.strip().lower()],
            "subject": subject,
            "html": html_body,
            "text": text_body,
        }
        try:
            async with httpx.AsyncClient(
                timeout=10.0,
                transport=self._transport,
            ) as client:
                resp = await client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            logger.warning("Resend email delivery failed (%s)", type(exc).__name__)
            return False

        if 200 <= resp.status_code < 300:
            return True

        logger.warning("Resend returned status %s", resp.status_code)
        return False

    async def send_otp_email(
        self,
        *,
        to_email: str,
        full_name: str,
        otp_code: str,
        purpose: Literal["activation", "recovery"],
    ) -> bool:
        safe_name = html.escape(full_name.strip() or "Team Member")
        safe_otp = html.escape(otp_code.strip())
        if purpose == "recovery":
            subject = "YUVEXA Password Reset OTP"
            heading = "Reset your YUVEXA workspace password"
            instruction = (
                "Enter the one-time verification code below in the YUVEXA mobile app "
                "to reset your password."
            )
            caution = "If you did not request a password reset, please notify HR immediately."
        else:
            subject = "YUVEXA Account Activation OTP"
            heading = "Verify your YUVEXA workspace email"
            instruction = (
                "Enter the one-time verification code below in the YUVEXA mobile app "
                "to verify your @yuvexa.co.in account and set your password."
            )
            caution = "If you were not expecting this activation request, you may ignore it."

        body_html = (
            f'<p style="margin:0 0 12px;font-size:15px;color:#3A2B22;">Hi {safe_name},</p>'
            '<p style="margin:0 0 16px;font-size:15px;line-height:1.55;color:#3A2B22;">'
            f"{instruction}</p>"
            '<div style="margin:24px 0;padding:18px;background-color:#FFFFFF;'
            'border:1px solid #E7DED2;border-radius:12px;text-align:center;">'
            '<div style="font-size:11px;text-transform:uppercase;letter-spacing:1.4px;'
            'color:#81776F;margin-bottom:6px;">One-Time Passcode</div>'
            '<div style="font-size:32px;font-weight:800;letter-spacing:8px;'
            f'color:#D95532;">{safe_otp}</div></div>'
            f'<p style="margin:0;font-size:13px;line-height:1.5;color:#81776F;">{caution}</p>'
        )
        html_body = self._render_email_shell(
            heading=heading,
            body_html=body_html,
            footer_text="YUVEXA Workspace • @yuvexa.co.in",
        )
        text_body = (
            f"Hi {full_name.strip() or 'Team Member'},\n\n"
            f"{instruction}\n\n"
            f"Your OTP: {otp_code.strip()}\n\n"
            f"{caution}\n"
            "YUVEXA Employee Workspace"
        )
        return await self._send_email(
            to_email=to_email,
            subject=subject,
            html_body=html_body,
            text_body=text_body,
        )

    async def send_welcome_email(
        self,
        *,
        to_email: str,
        full_name: str,
        employee_code: str,
        department: str,
        designation: str,
    ) -> bool:
        safe_name = html.escape(full_name.strip() or "Team Member")
        safe_email = html.escape(to_email.strip().lower())
        safe_code = html.escape(employee_code.strip())
        safe_dept = html.escape(department.strip())
        safe_desig = html.escape(designation.strip())

        subject = "Welcome to YUVEXA Employee Workspace"
        body_html = (
            f'<p style="margin:0 0 12px;font-size:15px;color:#3A2B22;">Hi {safe_name},</p>'
            '<p style="margin:0 0 12px;font-size:15px;line-height:1.55;color:#3A2B22;">'
            "HR has provisioned your YUVEXA CRM workspace profile:</p>"
            '<div style="margin:16px 0;padding:16px;background-color:#FFFFFF;'
            'border:1px solid #E7DED2;border-radius:12px;">'
            '<ul style="margin:0;padding-left:18px;font-size:14px;line-height:1.7;'
            'color:#211812;">'
            f"<li><strong>Work Email:</strong> {safe_email}</li>"
            f"<li><strong>Employee Code:</strong> {safe_code}</li>"
            f"<li><strong>Department:</strong> {safe_dept}</li>"
            f"<li><strong>Designation:</strong> {safe_desig}</li>"
            "</ul></div>"
            '<p style="margin:0;font-size:14px;line-height:1.55;color:#3A2B22;">'
            "Open the YUVEXA mobile app and sign in with Google "
            "(<code>@yuvexa.co.in</code>) or tap <strong>Accept Invite</strong> to verify "
            "your email with a one-time OTP and set your password.</p>"
        )
        html_body = self._render_email_shell(
            heading="Your YUVEXA account is ready",
            body_html=body_html,
            footer_text="YUVEXA Workspace • @yuvexa.co.in",
        )
        text_body = (
            f"Hi {full_name.strip() or 'Team Member'},\n\n"
            "HR has provisioned your YUVEXA CRM workspace profile:\n"
            f"- Work Email: {to_email.strip().lower()}\n"
            f"- Employee Code: {employee_code}\n"
            f"- Department: {department}\n"
            f"- Designation: {designation}\n\n"
            "Open the YUVEXA mobile app and sign in with Google (@yuvexa.co.in) or tap "
            "Accept Invite to verify your email with an OTP and set your password.\n"
        )
        return await self._send_email(
            to_email=to_email,
            subject=subject,
            html_body=html_body,
            text_body=text_body,
        )

    async def send_notification_email(
        self,
        *,
        to_email: str,
        full_name: str,
        subject: str,
        heading: str,
        badge_label: str,
        summary: str,
        details: list[tuple[str, str]] | None = None,
        action_hint: str = "Open the YUVEXA mobile app to review the details.",
    ) -> bool:
        safe_name = html.escape(full_name.strip() or "Team Member")
        safe_heading = html.escape(heading.strip())
        safe_badge = html.escape(badge_label.strip())
        safe_summary = html.escape(summary.strip())
        safe_hint = html.escape(action_hint.strip())

        detail_items = ""
        text_details = ""
        if details:
            rows = "".join(
                f"<li><strong>{html.escape(k)}:</strong> {html.escape(v)}</li>"
                for k, v in details
                if v.strip()
            )
            if rows:
                detail_items = (
                    '<div style="margin:16px 0;padding:16px;background-color:#FFFFFF;'
                    'border:1px solid #E7DED2;border-radius:12px;">'
                    '<ul style="margin:0;padding-left:18px;font-size:14px;line-height:1.7;'
                    f'color:#211812;">{rows}</ul></div>'
                )
                text_details = "\n" + "\n".join(
                    f"- {k}: {v}" for k, v in details if v.strip()
                ) + "\n"

        body_html = (
            '<div style="margin:0 0 14px;">'
            '<span style="display:inline-block;padding:4px 12px;border-radius:999px;'
            'background-color:#F8EDDE;border:1px solid #E7DED2;color:#9A6A44;'
            'font-size:11px;font-weight:700;letter-spacing:0.9px;'
            f'text-transform:uppercase;">{safe_badge}</span></div>'
            f'<p style="margin:0 0 12px;font-size:15px;color:#3A2B22;">Hi {safe_name},</p>'
            f'<p style="margin:0 0 14px;font-size:15px;line-height:1.55;color:#3A2B22;">'
            f"{safe_summary}</p>"
            f"{detail_items}"
            f'<p style="margin:0;font-size:13px;line-height:1.5;color:#81776F;">{safe_hint}</p>'
        )
        html_body = self._render_email_shell(
            heading=safe_heading,
            body_html=body_html,
            footer_text="YUVEXA Workspace • @yuvexa.co.in",
        )
        text_body = (
            f"Hi {full_name.strip() or 'Team Member'},\n\n"
            f"[{badge_label.strip()}] {heading.strip()}\n"
            f"{summary.strip()}\n"
            f"{text_details}\n"
            f"{action_hint.strip()}\n"
        )
        return await self._send_email(
            to_email=to_email,
            subject=subject,
            html_body=html_body,
            text_body=text_body,
        )
