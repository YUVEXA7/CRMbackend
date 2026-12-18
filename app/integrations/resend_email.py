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
        self._transport = transport

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key and self._from_email)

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

        html_body = (
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="background-color:#F6F1E7;padding:32px 16px;'
            "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,"
            'sans-serif;">'
            '<tr><td align="center">'
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="max-width:520px;background-color:#FAF7F2;border:1px solid #E7DED2;'
            'border-radius:16px;overflow:hidden;">'
            '<tr><td style="background-color:#211812;padding:20px 28px;">'
            '<span style="display:inline-block;background-color:#D95532;color:#FFFFFF;'
            "font-weight:800;font-size:13px;letter-spacing:1.5px;padding:6px 12px;"
            'border-radius:8px;">YUVEXA</span>'
            '<span style="color:#F6F1E7;font-size:13px;margin-left:10px;">'
            "Employee Workspace</span></td></tr>"
            '<tr><td style="padding:28px;color:#211812;">'
            f'<h2 style="margin:0 0 10px;font-size:20px;color:#211812;">{heading}</h2>'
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
            "</td></tr>"
            '<tr><td style="padding:16px 28px;border-top:1px solid #E7DED2;font-size:12px;'
            'color:#81776F;">YUVEXA Workspace • @yuvexa.co.in</td></tr>'
            "</table></td></tr></table>"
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
        html_body = (
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="background-color:#F6F1E7;padding:32px 16px;'
            "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,"
            'sans-serif;">'
            '<tr><td align="center">'
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="max-width:520px;background-color:#FAF7F2;border:1px solid #E7DED2;'
            'border-radius:16px;overflow:hidden;">'
            '<tr><td style="background-color:#211812;padding:20px 28px;">'
            '<span style="display:inline-block;background-color:#D95532;color:#FFFFFF;'
            "font-weight:800;font-size:13px;letter-spacing:1.5px;padding:6px 12px;"
            'border-radius:8px;">YUVEXA</span>'
            '<span style="color:#F6F1E7;font-size:13px;margin-left:10px;">'
            "Employee Workspace</span></td></tr>"
            '<tr><td style="padding:28px;color:#211812;">'
            '<h2 style="margin:0 0 10px;font-size:20px;color:#211812;">'
            "Your YUVEXA account is ready</h2>"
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
            "your email with a one-time OTP and set your password.</p></td></tr>"
            '<tr><td style="padding:16px 28px;border-top:1px solid #E7DED2;font-size:12px;'
            'color:#81776F;">YUVEXA Workspace • @yuvexa.co.in</td></tr>'
            "</table></td></tr></table>"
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
