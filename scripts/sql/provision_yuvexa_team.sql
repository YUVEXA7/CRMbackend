-- YUVEXA CRM Production Team Provisioning Script (Idempotent PostgreSQL)
-- Run directly in Supabase Dashboard -> SQL Editor -> Run.
-- Roster:
--   Aditya Pai       (adityapai@yuvexa.co.in)    -> super_admin | Sales         | Active
--   Anagha Prabhu    (anagharprabhu@yuvexa.co.in)-> hr_admin    | People & HR   | Active
--   Darshan Urs      (darshanurs@yuvexa.co.in)   -> employee    | IT            | Active
--   Chirag Shetty    (chiragshetty@yuvexa.co.in) -> employee    | IT            | Active
--   Dhanush Urs      (dhanushurs@yuvexa.co.in)   -> employee    | Sales         | Active
--   Krishn Kumar     (krishnkumar@yuvexa.co.in)  -> employee    | Sales         | Active
--   Sindhuri Margala (sindhuri@yuvexa.co.in)     -> employee    | Sales         | Active
--   Ganesh Munigonda (ganeshm@yuvexa.co.in)      -> employee    | Sales         | Suspended
--   Chandra Mouli    (chandramouli@yuvexa.co.in) -> employee    | IT            | Active
-- Note: admin@yuvexa.co.in is omitted as a shared mailbox for least-privilege security.

BEGIN;

-- 1. Ensure RBAC roles exist
INSERT INTO roles (id, code, label, description, created_at)
VALUES
  (gen_random_uuid(), 'employee', 'Employee', 'Personal attendance, leave, tasks & payslips', now()),
  (gen_random_uuid(), 'manager', 'Manager', 'Team attendance, approvals, tasks & reviews', now()),
  (gen_random_uuid(), 'hr_admin', 'HR Admin', 'People, invitations, final leave & payroll runs', now()),
  (gen_random_uuid(), 'super_admin', 'Super Admin', 'Organization overview, roles, payroll & settings', now())
ON CONFLICT (code) DO NOTHING;

-- 2. Ensure RBAC permissions & mappings exist
INSERT INTO permissions (id, code, category, description)
VALUES
  (gen_random_uuid(), 'dashboard:read', 'Dashboard', 'Approved RBAC permission: dashboard:read'),
  (gen_random_uuid(), 'profile:read_own', 'Profile', 'Approved RBAC permission: profile:read_own'),
  (gen_random_uuid(), 'profile:update_own', 'Profile', 'Approved RBAC permission: profile:update_own'),
  (gen_random_uuid(), 'employees:read_team', 'Employees', 'Approved RBAC permission: employees:read_team'),
  (gen_random_uuid(), 'employees:read_all', 'Employees', 'Approved RBAC permission: employees:read_all'),
  (gen_random_uuid(), 'employees:write', 'Employees', 'Approved RBAC permission: employees:write'),
  (gen_random_uuid(), 'invitations:manage', 'Invitations', 'Approved RBAC permission: invitations:manage'),
  (gen_random_uuid(), 'roles:read', 'Roles', 'Approved RBAC permission: roles:read'),
  (gen_random_uuid(), 'roles:assign', 'Roles', 'Approved RBAC permission: roles:assign'),
  (gen_random_uuid(), 'settings:read', 'Settings', 'Approved RBAC permission: settings:read'),
  (gen_random_uuid(), 'settings:write', 'Settings', 'Approved RBAC permission: settings:write'),
  (gen_random_uuid(), 'attendance:own', 'Attendance', 'Approved RBAC permission: attendance:own'),
  (gen_random_uuid(), 'attendance:read_team', 'Attendance', 'Approved RBAC permission: attendance:read_team'),
  (gen_random_uuid(), 'attendance:read_all', 'Attendance', 'Approved RBAC permission: attendance:read_all'),
  (gen_random_uuid(), 'attendance:adjust_approve', 'Attendance', 'Approved RBAC permission: attendance:adjust_approve'),
  (gen_random_uuid(), 'leave:own', 'Leave', 'Approved RBAC permission: leave:own'),
  (gen_random_uuid(), 'leave:approve_manager', 'Leave', 'Approved RBAC permission: leave:approve_manager'),
  (gen_random_uuid(), 'leave:approve_hr', 'Leave', 'Approved RBAC permission: leave:approve_hr'),
  (gen_random_uuid(), 'payslips:read_own', 'Payslips', 'Approved RBAC permission: payslips:read_own'),
  (gen_random_uuid(), 'payroll:administer', 'Payroll', 'Approved RBAC permission: payroll:administer'),
  (gen_random_uuid(), 'tasks:participate', 'Tasks', 'Approved RBAC permission: tasks:participate'),
  (gen_random_uuid(), 'tasks:manage', 'Tasks', 'Approved RBAC permission: tasks:manage'),
  (gen_random_uuid(), 'projects:participate', 'Projects', 'Approved RBAC permission: projects:participate'),
  (gen_random_uuid(), 'projects:manage', 'Projects', 'Approved RBAC permission: projects:manage'),
  (gen_random_uuid(), 'announcements:read', 'Announcements', 'Approved RBAC permission: announcements:read'),
  (gen_random_uuid(), 'announcements:manage', 'Announcements', 'Approved RBAC permission: announcements:manage'),
  (gen_random_uuid(), 'documents:read_authorized', 'Documents', 'Approved RBAC permission: documents:read_authorized'),
  (gen_random_uuid(), 'documents:upload_personal', 'Documents', 'Approved RBAC permission: documents:upload_personal'),
  (gen_random_uuid(), 'documents:manage_all', 'Documents', 'Approved RBAC permission: documents:manage_all'),
  (gen_random_uuid(), 'performance:own', 'Performance', 'Approved RBAC permission: performance:own'),
  (gen_random_uuid(), 'performance:review_manager', 'Performance', 'Approved RBAC permission: performance:review_manager'),
  (gen_random_uuid(), 'performance:manage_cycles', 'Performance', 'Approved RBAC permission: performance:manage_cycles'),
  (gen_random_uuid(), 'notifications:own', 'Notifications', 'Approved RBAC permission: notifications:own')
ON CONFLICT (code) DO NOTHING;

INSERT INTO role_permissions (role_id, permission_id)
SELECT r.id, p.id
FROM roles r
JOIN permissions p ON (
  (r.code = 'super_admin')
  OR (r.code = 'hr_admin' AND p.code IN (
    'dashboard:read','profile:read_own','profile:update_own','employees:read_team',
    'employees:read_all','employees:write','invitations:manage','roles:read','settings:read',
    'attendance:own','attendance:read_team','attendance:read_all','attendance:adjust_approve',
    'leave:own','leave:approve_hr','payslips:read_own','payroll:administer',
    'tasks:participate','tasks:manage','projects:participate','projects:manage',
    'announcements:read','announcements:manage','documents:read_authorized',
    'documents:upload_personal','documents:manage_all','performance:own',
    'performance:manage_cycles','notifications:own'
  ))
  OR (r.code = 'manager' AND p.code IN (
    'dashboard:read','profile:read_own','profile:update_own','employees:read_team',
    'attendance:own','attendance:read_team','leave:own','leave:approve_manager',
    'payslips:read_own','tasks:participate','tasks:manage','projects:participate',
    'projects:manage','announcements:read','documents:read_authorized',
    'documents:upload_personal','performance:own','performance:review_manager',
    'notifications:own'
  ))
  OR (r.code = 'employee' AND p.code IN (
    'dashboard:read','profile:read_own','profile:update_own','attendance:own','leave:own',
    'payslips:read_own','tasks:participate','projects:participate','announcements:read',
    'documents:read_authorized','documents:upload_personal','performance:own','notifications:own'
  ))
)
ON CONFLICT (role_id, permission_id) DO NOTHING;

-- 3. Ensure departments, designations, and leave types exist
INSERT INTO departments (id, name, code, is_active, created_at, updated_at)
VALUES
  (gen_random_uuid(), 'Sales', 'SLS', true, now(), now()),
  (gen_random_uuid(), 'IT', 'IT', true, now(), now()),
  (gen_random_uuid(), 'People & HR', 'HR', true, now(), now()),
  (gen_random_uuid(), 'Engineering', 'ENG', true, now(), now()),
  (gen_random_uuid(), 'Product Design', 'DSN', true, now(), now()),
  (gen_random_uuid(), 'Quality Assurance', 'QA', true, now(), now()),
  (gen_random_uuid(), 'Operations', 'OPS', true, now(), now()),
  (gen_random_uuid(), 'Executive', 'EXEC', true, now(), now())
ON CONFLICT (name) DO NOTHING;

INSERT INTO designations (id, title, is_active, created_at, updated_at)
VALUES
  (gen_random_uuid(), 'Sales Head', true, now(), now()),
  (gen_random_uuid(), 'Sales Executive', true, now(), now()),
  (gen_random_uuid(), 'IT Engineer', true, now(), now()),
  (gen_random_uuid(), 'HR Administrator', true, now(), now()),
  (gen_random_uuid(), 'Super Admin & Director', true, now(), now()),
  (gen_random_uuid(), 'Engineer', true, now(), now()),
  (gen_random_uuid(), 'Backend Engineer', true, now(), now()),
  (gen_random_uuid(), 'QA Lead', true, now(), now()),
  (gen_random_uuid(), 'Senior Product Designer', true, now(), now()),
  (gen_random_uuid(), 'Engineering Manager', true, now(), now())
ON CONFLICT (title) DO NOTHING;

INSERT INTO leave_types (id, code, name, default_annual_quota, requires_balance)
VALUES
  (gen_random_uuid(), 'CL', 'Casual Leave', 12, true),
  (gen_random_uuid(), 'SL', 'Sick Leave', 10, true),
  (gen_random_uuid(), 'EL', 'Earned Leave', 15, true)
ON CONFLICT (code) DO NOTHING;

-- 4. Upsert YUVEXA team members safely (preserving existing auth_user_id and allocating free codes)
DO $$
DECLARE
  v_aditya_id uuid;
  v_rec RECORD;
  v_emp_id uuid;
  v_dept_id uuid;
  v_desig_id uuid;
  v_role_id uuid;
  v_code text;
  v_num int;
BEGIN
  FOR v_rec IN
    SELECT * FROM (VALUES
      ('YUV-001', 'Aditya Pai',       'adityapai@yuvexa.co.in',     'super_admin', 'Sales',       'Sales Head',       'Active'),
      ('YUV-002', 'Anagha Prabhu',    'anagharprabhu@yuvexa.co.in', 'hr_admin',    'People & HR', 'HR Administrator', 'Active'),
      ('YUV-003', 'Darshan Urs',      'darshanurs@yuvexa.co.in',    'employee',    'IT',          'IT Engineer',      'Active'),
      ('YUV-004', 'Chirag Shetty',    'chiragshetty@yuvexa.co.in',  'employee',    'IT',          'IT Engineer',      'Active'),
      ('YUV-005', 'Dhanush Urs',      'dhanushurs@yuvexa.co.in',    'employee',    'Sales',       'Sales Executive',  'Active'),
      ('YUV-006', 'Krishn Kumar',     'krishnkumar@yuvexa.co.in',   'employee',    'Sales',       'Sales Executive',  'Active'),
      ('YUV-007', 'Sindhuri Margala', 'sindhuri@yuvexa.co.in',      'employee',    'Sales',       'Sales Executive',  'Active'),
      ('YUV-008', 'Ganesh Munigonda', 'ganeshm@yuvexa.co.in',       'employee',    'Sales',       'Sales Executive',  'Suspended'),
      ('YUV-009', 'Chandra Mouli',    'chandramouli@yuvexa.co.in',  'employee',    'IT',          'IT Engineer',      'Active')
    ) AS t(pref_code, full_name, work_email, role_code, dept_name, desig_title, status)
  LOOP
    SELECT id INTO v_dept_id FROM departments WHERE name = v_rec.dept_name LIMIT 1;
    SELECT id INTO v_desig_id FROM designations WHERE title = v_rec.desig_title LIMIT 1;
    SELECT id INTO v_role_id FROM roles WHERE code = v_rec.role_code LIMIT 1;

    SELECT id INTO v_emp_id FROM employees WHERE lower(work_email) = lower(v_rec.work_email) LIMIT 1;

    IF v_emp_id IS NULL THEN
      v_code := v_rec.pref_code;
      IF EXISTS (SELECT 1 FROM employees WHERE upper(employee_code) = upper(v_code)) THEN
        v_num := 1;
        LOOP
          v_code := 'YUV-' || lpad(v_num::text, 3, '0');
          EXIT WHEN NOT EXISTS (SELECT 1 FROM employees WHERE upper(employee_code) = upper(v_code));
          v_num := v_num + 1;
        END LOOP;
      END IF;

      INSERT INTO employees (
        id, employee_code, full_name, work_email, phone,
        department_id, designation_id, role_id,
        joining_date, employment_type, office_location, status,
        created_at, updated_at
      )
      VALUES (
        gen_random_uuid(), v_code, v_rec.full_name, lower(v_rec.work_email), '+91 00000 00000',
        v_dept_id, v_desig_id, v_role_id,
        CURRENT_DATE, 'Full-Time', 'YUVEXA Bengaluru HQ', v_rec.status,
        now(), now()
      )
      RETURNING id INTO v_emp_id;
    ELSE
      UPDATE employees
      SET full_name = v_rec.full_name,
          department_id = v_dept_id,
          designation_id = v_desig_id,
          role_id = v_role_id,
          status = v_rec.status,
          updated_at = now()
      WHERE id = v_emp_id;
    END IF;
  END LOOP;

  -- Link reporting manager to Aditya Pai for team members
  SELECT id INTO v_aditya_id FROM employees WHERE lower(work_email) = 'adityapai@yuvexa.co.in' LIMIT 1;
  IF v_aditya_id IS NOT NULL THEN
    UPDATE employees
    SET reporting_manager_id = v_aditya_id,
        updated_at = now()
    WHERE lower(work_email) IN (
      'anagharprabhu@yuvexa.co.in',
      'darshanurs@yuvexa.co.in',
      'chiragshetty@yuvexa.co.in',
      'dhanushurs@yuvexa.co.in',
      'krishnkumar@yuvexa.co.in',
      'sindhuri@yuvexa.co.in',
      'ganeshm@yuvexa.co.in',
      'chandramouli@yuvexa.co.in'
    )
    AND id <> v_aditya_id;
  END IF;
END $$;

-- 5. Initialize Leave Balances for Active team members (current & next year)
INSERT INTO leave_balances (
  id, employee_id, leave_type_id, year, total_days, used_days, pending_days, created_at, updated_at
)
SELECT
  gen_random_uuid(),
  e.id,
  lt.id,
  yr.y,
  lt.default_annual_quota::numeric(5,1),
  0.0,
  0.0,
  now(),
  now()
FROM employees e
CROSS JOIN leave_types lt
CROSS JOIN (
  SELECT EXTRACT(YEAR FROM CURRENT_DATE)::int AS y
  UNION ALL
  SELECT (EXTRACT(YEAR FROM CURRENT_DATE)::int + 1) AS y
) yr
WHERE e.status = 'Active'
  AND lt.requires_balance = true
  AND lower(e.work_email) IN (
    'adityapai@yuvexa.co.in',
    'anagharprabhu@yuvexa.co.in',
    'darshanurs@yuvexa.co.in',
    'chiragshetty@yuvexa.co.in',
    'dhanushurs@yuvexa.co.in',
    'krishnkumar@yuvexa.co.in',
    'sindhuri@yuvexa.co.in',
    'chandramouli@yuvexa.co.in'
  )
ON CONFLICT (employee_id, leave_type_id, year) DO NOTHING;

COMMIT;
