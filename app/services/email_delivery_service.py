import html

import resend

from app.core.config import settings


class EmailDeliveryError(RuntimeError):
    """Raised when an email cannot be delivered."""


def send_verification_email(
    recipient_email: str,
    verification_code: str,
) -> None:
    if not settings.RESEND_API_KEY:
        raise EmailDeliveryError("Resend API key is not configured.")

    resend.api_key = settings.RESEND_API_KEY

    params = {
        "from": settings.EMAIL_FROM,
        "to": [recipient_email],
        "subject": "Verify your TEM-TECH account",
        "html": f"""
        <div style="font-family: Arial, sans-serif; max-width: 520px;
                    margin: auto; padding: 24px; color: #222;">
            <h2>TEM-TECH Communication Store</h2>
            <p>Welcome to TEM-TECH!</p>
            <p>Please use this code to verify your email address:</p>
            <div style="background: #f4f4f4; padding: 20px;
                        text-align: center; border-radius: 8px;">
                <h1 style="letter-spacing: 8px; margin: 0;">
                    {html.escape(verification_code)}
                </h1>
            </div>
            <p>This code expires in 5 minutes.</p>
            <p>If you did not create this account, ignore this email.</p>
            <p>Thank you,<br>TEM-TECH Communication Store</p>
        </div>
        """,
        "text": (
            "Welcome to TEM-TECH Communication Store.\n\n"
            f"Your email verification code is: {verification_code}\n\n"
            "This code expires in 5 minutes."
        ),
    }

    try:
        resend.Emails.send(params)
    except Exception as exc:
        raise EmailDeliveryError(
            "Unable to send the verification email."
        ) from exc


def send_staff_invitation_email(
    recipient_email: str,
    first_name: str,
    activation_url: str,
) -> None:
    if not settings.RESEND_API_KEY:
        raise EmailDeliveryError("Resend API key is not configured.")

    resend.api_key = settings.RESEND_API_KEY

    safe_first_name = html.escape(first_name)
    safe_activation_url = html.escape(activation_url, quote=True)

    params = {
        "from": settings.EMAIL_FROM,
        "to": [recipient_email],
        "subject": "TEM-TECH staff account invitation",
        "html": f"""
        <div style="font-family: Arial, sans-serif; max-width: 560px;
                    margin: auto; padding: 24px; color: #222;">
            <h2>TEM-TECH Communication Store</h2>

            <p>Hello {safe_first_name},</p>

            <p>
                You have been invited to join the TEM-TECH
                Communication staff platform.
            </p>

            <p>
                Use the secure link below to activate your account
                and create your password.
            </p>

            <p style="margin: 28px 0;">
                <a href="{safe_activation_url}"
                   style="background: #c62828; color: #fff;
                          padding: 14px 22px; text-decoration: none;
                          border-radius: 5px; display: inline-block;">
                    Activate Staff Account
                </a>
            </p>

            <p>This invitation expires in 24 hours and can only be used once.</p>

            <p>
                If you were not expecting this invitation, you can
                safely ignore this email.
            </p>

            <p>Thank you,<br>TEM-TECH Communication Store</p>
        </div>
        """,
        "text": (
            f"Hello {first_name},\n\n"
            "You have been invited to join the TEM-TECH staff platform.\n\n"
            "Activate your account using this link:\n"
            f"{activation_url}\n\n"
            "This invitation expires in 24 hours and can only be used once."
        ),
    }

    try:
        resend.Emails.send(params)
    except Exception as exc:
        raise EmailDeliveryError(
            "Unable to send the staff invitation email."
        ) from exc