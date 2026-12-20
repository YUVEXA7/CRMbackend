# Connecting Google Workspace (`@yuvexa.co.in`) to YUVEXA CRM

This guide covers connecting **all four** Google Workspace integrations to `CRM/backend` and `CRM/mobile`:
1. **Google Workspace SSO (`Continue with Google (@yuvexa.co.in)`)**
2. **Google Workspace Directory Sync** (Admin SDK auto-provisioning of `@yuvexa.co.in` staff into CRM `employees`)
3. **Google Calendar Sync** (auto-pushing HR-approved leaves + organization holidays)
4. **Google Drive Document Mirror** (mirroring CRM uploaded files to a Google Drive folder)

---

## 1. Google Workspace SSO (Sign-In with Google)

Already wired in `CRM/mobile` -> `POST /api/v1/auth/google` -> Supabase -> PostgreSQL.

1. In **Google Cloud Console -> APIs & Services -> OAuth consent screen**:
   - Set **User Type** to **Internal** (restricts login to your `@yuvexa.co.in` Workspace org without Google verification delays).
2. In **Google Cloud Console -> Credentials**:
   - **Web Client**: `451918655571-jcn2n893jutp20mlev0e4epbikt82jks.apps.googleusercontent.com`
     - Authorized redirect URI: `https://qanppsvzpdixnvlovkra.supabase.co/auth/v1/callback`
   - **Android Client**:
     - Package name: `com.yuvexa.yuvexa_employee_app`
     - SHA-1: SHA-1 of your Android APK signing keystore (note `CRM/mobile/android/app/build.gradle.kts` currently signs release builds with `debug` unless you configure a release keystore).
3. In **Google Workspace Admin (`admin.google.com`)**:
   - Go to **Security -> Access and data control -> API controls -> App access control** and mark both OAuth Client IDs as **Trusted**.
4. In **Supabase Dashboard -> Authentication -> Providers -> Google**:
   - Enable **Google**, add the Web Client ID & Client Secret, and enable **Skip nonce checks** for native Android `google_sign_in` ID tokens.
5. In the CRM, ensure each employee's `@yuvexa.co.in` work email is created and `Active` (either via **HR Invitations** or **Directory Sync** below).

---

## 2. Google Workspace Service Account (Directory, Calendar & Drive)

1. In the same **Google Cloud Console** project, enable these APIs under **APIs & Services -> Library**:
   - **Admin SDK API**
   - **Google Calendar API**
   - **Google Drive API**
2. Go to **IAM & Admin -> Service Accounts -> Create Service Account**:
   - Create e.g. `yuvexa-crm-workspace`.
   - Open the Service Account -> **Keys -> Add Key -> Create new key -> JSON** and save the JSON (`client_email`, `private_key`).
   - Copy its **Unique ID (OAuth2 Client ID)**.
3. Authorize **Domain-Wide Delegation** in **Google Workspace Admin (`admin.google.com`)**:
   - Go to **Security -> Access and data control -> API controls -> Manage Domain Wide Delegation -> Add new**.
   - Paste the Service Account **Unique ID**.
   - Add these exact **OAuth Scopes** (comma-separated):
     ```text
     https://www.googleapis.com/auth/admin.directory.user.readonly,https://www.googleapis.com/auth/calendar.events,https://www.googleapis.com/auth/drive.file
     ```
4. Share / pick target destinations:
   - **Calendar**: Create or share a Workspace calendar with the Super Admin user (`GOOGLE_WORKSPACE_ADMIN_EMAIL`) and copy its Calendar ID (or use `primary`).
   - **Google Drive**: Create a Workspace folder / Shared Drive folder accessible by `GOOGLE_WORKSPACE_ADMIN_EMAIL`, and copy the folder ID from its URL (`https://drive.google.com/drive/folders/<FOLDER_ID>`).

---

## 3. Railway Backend Environment Variables

Set these variables on your Railway FastAPI service and redeploy:

| Variable | Value |
| --- | --- |
| `GOOGLE_WORKSPACE_DOMAIN` | `yuvexa.co.in` |
| `GOOGLE_OAUTH_CLIENT_ID` | `451918655571-jcn2n893jutp20mlev0e4epbikt82jks.apps.googleusercontent.com` |
| `GOOGLE_WORKSPACE_CLIENT_EMAIL` | Service account `client_email` from JSON key |
| `GOOGLE_WORKSPACE_PRIVATE_KEY` | Service account `private_key` from JSON key (`-----BEGIN PRIVATE KEY-----...`) |
| `GOOGLE_WORKSPACE_ADMIN_EMAIL` | Workspace Super Admin email (e.g. `admin@yuvexa.co.in`) |
| `GOOGLE_WORKSPACE_CALENDAR_ID` | Target calendar ID (e.g. `primary` or team calendar ID) |
| `GOOGLE_WORKSPACE_DRIVE_FOLDER_ID` | Target Google Drive folder ID for CRM document mirroring |

---

## 4. Using It in the Mobile App & API

Once deployed, sign in as **Super Admin** and open **Drawer -> Organization Settings**:
- View live status badges for **SSO**, **Directory**, **Calendar**, and **Drive**.
- Tap **Sync Workspace Users (`@yuvexa.co.in`)** (`POST /api/v1/integrations/google-workspace/directory/sync`) to import new users and sync suspended accounts.
- Tap **Sync Holidays & Approved Leaves** (`POST /api/v1/integrations/google-workspace/calendar/sync`) to populate the Workspace Calendar idempotently. Going forward, newly HR-approved leaves automatically sync on approval.
- Tap **Inspect Mirrored Drive Files** (`GET /api/v1/integrations/google-workspace/drive/files`) to browse documents automatically mirrored on upload (`POST /api/v1/documents/upload`).
