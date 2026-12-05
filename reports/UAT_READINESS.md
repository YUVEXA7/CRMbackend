# YUVEXA Backend — UAT Environment Readiness Plan (Phase 6.6)

*Do not use production Supabase (`qanppsvzpdixnvlovkra.supabase.co`) or production employee records for UAT.*

---

## 1. Isolated UAT Infrastructure Blueprint
1. **Dedicated Supabase UAT Project:** Create a separate non-production Supabase project (`yuvexa-uat`).
2. **UAT PostgreSQL & Migrations:** Run `alembic upgrade head` (`0001` -> `0002` -> `0003`) against the UAT DB, then run `python scripts/seed_rbac.py`.
3. **UAT Supabase Auth & Storage:**
   - Configure email/password sign-in (disable public sign-up).
   - Create **private** Storage bucket `yuvexa-private-docs` (`public = false`).
   - Apply deny-by-default RLS policies on `anon` and `authenticated` PostgREST roles.
4. **Separate Railway UAT Service:** Deploy `CRM/backend/Dockerfile` to a dedicated `yuvexa-api-uat` Railway service with UAT env vars and `CORS_ALLOWED_ORIGINS` restricted to UAT origins.

---

## 2. Synthetic UAT Test Data & Accounts
Create synthetic UAT users in Supabase Auth + `employees` (linked via `auth_user_id`):
- **Super Admin:** `uat.superadmin@yuvexa.test` (`YUV-UAT-100`)
- **HR Admin:** `uat.hr@yuvexa.test` (`YUV-UAT-102`)
- **Manager:** `uat.manager@yuvexa.test` (`YUV-UAT-101`)
- **Employee:** `uat.employee@yuvexa.test` (`YUV-UAT-104`, `reporting_manager_id` -> `YUV-UAT-101`)

Seed synthetic UAT `departments`, `designations`, `leave_types` (`Casual Leave`, `Sick Leave`, `Earned Leave`, `Unpaid Leave`), `leave_balances`, `organization_holidays`, sample PDF documents, and a test `December 2026` payroll period.

---

## 3. UAT Cleanup Procedure
After UAT sign-off, truncate synthetic UAT tables or reset the `yuvexa-uat` database and delete UAT Storage objects before promoting the release tag to production.
