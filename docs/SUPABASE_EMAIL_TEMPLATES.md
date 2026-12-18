# YUVEXA — Supabase Auth Email Templates (Copy-Paste Reference)

Paste these into **Supabase Dashboard → Authentication → Emails → Templates**.
Every template embeds the official circular YUVEXA logo (`https://api.yuvexa.co.in/static/yuvexa-logo.png`), uses YUVEXA's brand colors (`#F6F1E7` Cream, `#211812` Espresso, `#D95532` Terracotta), and uses table-based inline CSS for Gmail, Outlook, and Apple Mail.

---

## 1. Magic Link (First-Time Account Activation OTP)

Used when an employee taps **Have an HR Invitation? Accept Invite** (`signInWithOtp`).

- **Subject:** `YUVEXA Account Activation OTP`

```html
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F6F1E7;padding:32px 16px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <tr>
    <td align="center">
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:520px;background-color:#FAF7F2;border:1px solid #E7DED2;border-radius:16px;overflow:hidden;">
        <tr>
          <td style="background-color:#211812;padding:18px 28px;">
            <table role="presentation" cellspacing="0" cellpadding="0">
              <tr>
                <td width="44" style="vertical-align:middle;">
                  <img src="https://api.yuvexa.co.in/static/yuvexa-logo.png" width="36" height="36" alt="YUVEXA" style="display:block;width:36px;height:36px;border-radius:50%;border:0;">
                </td>
                <td style="vertical-align:middle;">
                  <div style="color:#F6F1E7;font-size:15px;font-weight:800;letter-spacing:1.4px;">YUVEXA</div>
                  <div style="color:#B7ABA0;font-size:12px;">Employee Workspace</div>
                </td>
              </tr>
            </table>
          </td>
        </tr>
        <tr>
          <td style="padding:28px;color:#211812;">
            <h2 style="margin:0 0 10px;font-size:20px;color:#211812;">Verify your workspace email</h2>
            <p style="margin:0 0 16px;font-size:15px;line-height:1.55;color:#3A2B22;">
              Enter the one-time verification code below in the <strong>YUVEXA mobile app</strong> to activate <strong>{{ .Email }}</strong> and set your password.
            </p>
            <div style="margin:24px 0;padding:18px;background-color:#FFFFFF;border:1px solid #E7DED2;border-radius:12px;text-align:center;">
              <div style="font-size:11px;text-transform:uppercase;letter-spacing:1.4px;color:#81776F;margin-bottom:6px;">Activation OTP Code</div>
              <div style="font-size:32px;font-weight:800;letter-spacing:8px;color:#D95532;">{{ .Token }}</div>
            </div>
            <p style="margin:0;font-size:13px;line-height:1.5;color:#81776F;">
              Do not share this code with anyone. If you were not expecting an activation request, you can safely ignore this email.
            </p>
          </td>
        </tr>
        <tr>
          <td style="padding:16px 28px;border-top:1px solid #E7DED2;font-size:12px;color:#81776F;">
            YUVEXA Workspace • Invitation-only @yuvexa.co.in access
          </td>
        </tr>
      </table>
    </td>
  </tr>
</table>
```

---

## 2. Reset Password (Forgot Password OTP)

Used when an employee taps **Forgot password?** (`resetPasswordForEmail`).

- **Subject:** `YUVEXA Password Reset OTP`

```html
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F6F1E7;padding:32px 16px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <tr>
    <td align="center">
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:520px;background-color:#FAF7F2;border:1px solid #E7DED2;border-radius:16px;overflow:hidden;">
        <tr>
          <td style="background-color:#211812;padding:18px 28px;">
            <table role="presentation" cellspacing="0" cellpadding="0">
              <tr>
                <td width="44" style="vertical-align:middle;">
                  <img src="https://api.yuvexa.co.in/static/yuvexa-logo.png" width="36" height="36" alt="YUVEXA" style="display:block;width:36px;height:36px;border-radius:50%;border:0;">
                </td>
                <td style="vertical-align:middle;">
                  <div style="color:#F6F1E7;font-size:15px;font-weight:800;letter-spacing:1.4px;">YUVEXA</div>
                  <div style="color:#B7ABA0;font-size:12px;">Employee Workspace</div>
                </td>
              </tr>
            </table>
          </td>
        </tr>
        <tr>
          <td style="padding:28px;color:#211812;">
            <h2 style="margin:0 0 10px;font-size:20px;color:#211812;">Reset your workspace password</h2>
            <p style="margin:0 0 16px;font-size:15px;line-height:1.55;color:#3A2B22;">
              We received a password reset request for <strong>{{ .Email }}</strong>. Enter the verification code below in the <strong>YUVEXA mobile app</strong> to choose a new password.
            </p>
            <div style="margin:24px 0;padding:18px;background-color:#FFFFFF;border:1px solid #E7DED2;border-radius:12px;text-align:center;">
              <div style="font-size:11px;text-transform:uppercase;letter-spacing:1.4px;color:#81776F;margin-bottom:6px;">Password Reset OTP</div>
              <div style="font-size:32px;font-weight:800;letter-spacing:8px;color:#D95532;">{{ .Token }}</div>
            </div>
            <p style="margin:0;font-size:13px;line-height:1.5;color:#81776F;">
              If you did not request a password reset, please notify HR or your administrator immediately.
            </p>
          </td>
        </tr>
        <tr>
          <td style="padding:16px 28px;border-top:1px solid #E7DED2;font-size:12px;color:#81776F;">
            YUVEXA Workspace • Security Notification
          </td>
        </tr>
      </table>
    </td>
  </tr>
</table>
```

---

## 3. Invite User

- **Subject:** `You have been invited to YUVEXA Workspace`

```html
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F6F1E7;padding:32px 16px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <tr>
    <td align="center">
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:520px;background-color:#FAF7F2;border:1px solid #E7DED2;border-radius:16px;overflow:hidden;">
        <tr>
          <td style="background-color:#211812;padding:18px 28px;">
            <table role="presentation" cellspacing="0" cellpadding="0">
              <tr>
                <td width="44" style="vertical-align:middle;">
                  <img src="https://api.yuvexa.co.in/static/yuvexa-logo.png" width="36" height="36" alt="YUVEXA" style="display:block;width:36px;height:36px;border-radius:50%;border:0;">
                </td>
                <td style="vertical-align:middle;">
                  <div style="color:#F6F1E7;font-size:15px;font-weight:800;letter-spacing:1.4px;">YUVEXA</div>
                  <div style="color:#B7ABA0;font-size:12px;">Employee Workspace</div>
                </td>
              </tr>
            </table>
          </td>
        </tr>
        <tr>
          <td style="padding:28px;color:#211812;">
            <h2 style="margin:0 0 10px;font-size:20px;color:#211812;">Welcome to YUVEXA</h2>
            <p style="margin:0 0 16px;font-size:15px;line-height:1.55;color:#3A2B22;">
              Your workspace email <strong>{{ .Email }}</strong> has been invited to the YUVEXA CRM portal. Enter this code in the app under <strong>Accept Invite</strong>, or tap below:
            </p>
            <div style="margin:24px 0;padding:18px;background-color:#FFFFFF;border:1px solid #E7DED2;border-radius:12px;text-align:center;">
              <div style="font-size:11px;text-transform:uppercase;letter-spacing:1.4px;color:#81776F;margin-bottom:6px;">Invitation OTP</div>
              <div style="font-size:32px;font-weight:800;letter-spacing:8px;color:#D95532;">{{ .Token }}</div>
            </div>
            <p style="margin:0 0 18px;text-align:center;">
              <a href="{{ .ConfirmationURL }}" style="display:inline-block;background-color:#D95532;color:#FFFFFF;text-decoration:none;font-weight:700;font-size:14px;padding:12px 22px;border-radius:10px;">Accept Invitation</a>
            </p>
          </td>
        </tr>
      </table>
    </td>
  </tr>
</table>
```

---

## 4. Confirm Signup

- **Subject:** `Confirm your YUVEXA workspace signup`

```html
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F6F1E7;padding:32px 16px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <tr>
    <td align="center">
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:520px;background-color:#FAF7F2;border:1px solid #E7DED2;border-radius:16px;overflow:hidden;">
        <tr>
          <td style="background-color:#211812;padding:18px 28px;">
            <table role="presentation" cellspacing="0" cellpadding="0">
              <tr>
                <td width="44" style="vertical-align:middle;">
                  <img src="https://api.yuvexa.co.in/static/yuvexa-logo.png" width="36" height="36" alt="YUVEXA" style="display:block;width:36px;height:36px;border-radius:50%;border:0;">
                </td>
                <td style="vertical-align:middle;">
                  <div style="color:#F6F1E7;font-size:15px;font-weight:800;letter-spacing:1.4px;">YUVEXA</div>
                  <div style="color:#B7ABA0;font-size:12px;">Employee Workspace</div>
                </td>
              </tr>
            </table>
          </td>
        </tr>
        <tr>
          <td style="padding:28px;color:#211812;">
            <h2 style="margin:0 0 10px;font-size:20px;color:#211812;">Confirm your signup</h2>
            <p style="margin:0 0 16px;font-size:15px;line-height:1.55;color:#3A2B22;">
              Use the verification code below in the <strong>YUVEXA mobile app</strong> to confirm <strong>{{ .Email }}</strong>:
            </p>
            <div style="margin:24px 0;padding:18px;background-color:#FFFFFF;border:1px solid #E7DED2;border-radius:12px;text-align:center;">
              <div style="font-size:11px;text-transform:uppercase;letter-spacing:1.4px;color:#81776F;margin-bottom:6px;">Confirmation OTP</div>
              <div style="font-size:32px;font-weight:800;letter-spacing:8px;color:#D95532;">{{ .Token }}</div>
            </div>
            <p style="margin:0 0 18px;text-align:center;">
              <a href="{{ .ConfirmationURL }}" style="display:inline-block;background-color:#D95532;color:#FFFFFF;text-decoration:none;font-weight:700;font-size:14px;padding:12px 22px;border-radius:10px;">Confirm Email</a>
            </p>
          </td>
        </tr>
      </table>
    </td>
  </tr>
</table>
```

---

## 5. Change Email Address

- **Subject:** `Confirm email change for YUVEXA Workspace`

```html
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F6F1E7;padding:32px 16px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <tr>
    <td align="center">
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:520px;background-color:#FAF7F2;border:1px solid #E7DED2;border-radius:16px;overflow:hidden;">
        <tr>
          <td style="background-color:#211812;padding:18px 28px;">
            <table role="presentation" cellspacing="0" cellpadding="0">
              <tr>
                <td width="44" style="vertical-align:middle;">
                  <img src="https://api.yuvexa.co.in/static/yuvexa-logo.png" width="36" height="36" alt="YUVEXA" style="display:block;width:36px;height:36px;border-radius:50%;border:0;">
                </td>
                <td style="vertical-align:middle;">
                  <div style="color:#F6F1E7;font-size:15px;font-weight:800;letter-spacing:1.4px;">YUVEXA</div>
                  <div style="color:#B7ABA0;font-size:12px;">Employee Workspace</div>
                </td>
              </tr>
            </table>
          </td>
        </tr>
        <tr>
          <td style="padding:28px;color:#211812;">
            <h2 style="margin:0 0 10px;font-size:20px;color:#211812;">Confirm email address update</h2>
            <p style="margin:0 0 16px;font-size:15px;line-height:1.55;color:#3A2B22;">
              Confirm updating your YUVEXA workspace email from <strong>{{ .Email }}</strong> to <strong>{{ .NewEmail }}</strong>.
            </p>
            <div style="margin:24px 0;padding:18px;background-color:#FFFFFF;border:1px solid #E7DED2;border-radius:12px;text-align:center;">
              <div style="font-size:11px;text-transform:uppercase;letter-spacing:1.4px;color:#81776F;margin-bottom:6px;">Verification OTP</div>
              <div style="font-size:32px;font-weight:800;letter-spacing:8px;color:#D95532;">{{ .Token }}</div>
            </div>
            <p style="margin:0 0 18px;text-align:center;">
              <a href="{{ .ConfirmationURL }}" style="display:inline-block;background-color:#D95532;color:#FFFFFF;text-decoration:none;font-weight:700;font-size:14px;padding:12px 22px;border-radius:10px;">Confirm New Email</a>
            </p>
          </td>
        </tr>
      </table>
    </td>
  </tr>
</table>
```

---

## 6. Reauthentication

- **Subject:** `YUVEXA Security Verification Code`

```html
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F6F1E7;padding:32px 16px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <tr>
    <td align="center">
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:520px;background-color:#FAF7F2;border:1px solid #E7DED2;border-radius:16px;overflow:hidden;">
        <tr>
          <td style="background-color:#211812;padding:18px 28px;">
            <table role="presentation" cellspacing="0" cellpadding="0">
              <tr>
                <td width="44" style="vertical-align:middle;">
                  <img src="https://api.yuvexa.co.in/static/yuvexa-logo.png" width="36" height="36" alt="YUVEXA" style="display:block;width:36px;height:36px;border-radius:50%;border:0;">
                </td>
                <td style="vertical-align:middle;">
                  <div style="color:#F6F1E7;font-size:15px;font-weight:800;letter-spacing:1.4px;">YUVEXA</div>
                  <div style="color:#B7ABA0;font-size:12px;">Employee Workspace</div>
                </td>
              </tr>
            </table>
          </td>
        </tr>
        <tr>
          <td style="padding:28px;color:#211812;">
            <h2 style="margin:0 0 10px;font-size:20px;color:#211812;">Confirm security action</h2>
            <p style="margin:0 0 16px;font-size:15px;line-height:1.55;color:#3A2B22;">
              Use the one-time security code below to reauthenticate <strong>{{ .Email }}</strong>:
            </p>
            <div style="margin:24px 0;padding:18px;background-color:#FFFFFF;border:1px solid #E7DED2;border-radius:12px;text-align:center;">
              <div style="font-size:11px;text-transform:uppercase;letter-spacing:1.4px;color:#81776F;margin-bottom:6px;">Security Code</div>
              <div style="font-size:32px;font-weight:800;letter-spacing:8px;color:#D95532;">{{ .Token }}</div>
            </div>
          </td>
        </tr>
      </table>
    </td>
  </tr>
</table>
```
