# AnametaIOT HRMS
**Powered by +veGroww**

A production-structured HRMS built for 8 roles: **Super Admin, Manager, Contract Employee,
HR Operations, Finance & Accounts, Operations, HR Recruiter, Employee**.

**Super Admin** is the platform superuser. It can open every module and every record, in any
status, and it has its own **Admin Console** (`/admin`). See
[Super Admin & Admin Console](#super-admin--admin-console) below and `SUPER_ADMIN_BUILD.md`
for the release notes.

Every person in the system is fundamentally an employee — HR Operations, Recruiters, and
Managers are all employees too, just with additional capabilities layered on their base
employee record. Every user has a Manager (except the top of the org chart), and a **Manager
can onboard people directly onto their own team** — creating their profile and assigning
their role — without needing HR Operations to do it for them. HR Operations can still onboard
and manage anyone, anywhere in the org.

Stack: **Flask (REST API) + React (Vite) + MySQL**.

**Quick links:** [Run locally](#run-locally-windows) · [Push your changes](#push-your-changes) ·
[Deploy / update the Ubuntu server](#deploy--update-the-ubuntu-server) · [Super Admin](#super-admin--admin-console)

> Note on Contract Employees: their scope is intentionally narrow — they manage their own
> **Documents** and check their **Payroll**, that's it. No attendance, no leave, no recruitment
> access. This is enforced both in the UI (nav only shows Documents/Payroll/Profile) and
> server-side (`/api/leave/apply` returns 403 for this role).
>
> Every other role gets Clock In / Clock Out (enforced server-side on `/api/attendance/*`).

---

## Run locally (Windows)

You need Python 3.12, Node 18+ and MySQL (XAMPP is fine).

**1. Database**

- **New database:** after step 2 below (venv and `.env` ready), run `python reset_db.py` from
  `backend/`. It creates `anametaiot_hrms`, builds every table from the current models and
  loads the demo data. **It drops the database first, so never run it against data you need.**
- **Existing database (keep your data):** in phpMyAdmin, open `anametaiot_hrms` → **Import**,
  and import each `backend/migration_*.sql` you have not imported yet. For this release that
  is **`migration_super_admin_console.sql`**. Every migration is safe to re-run and only adds
  columns and tables.

**2. Backend** (terminal 1)

```powershell
cd backend
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env          # then set DB_PASSWORD, SECRET_KEY, JWT_SECRET_KEY
python run.py                   # http://localhost:5174
```

**3. Frontend** (terminal 2)

```powershell
cd frontend
copy .env.example .env
npm install
npm run dev                     # http://localhost:5173 (proxies /api and /static to :5174)
```

**4. Sign in.** The demo logins are listed in the next section. To create a Super Admin,
import `backend/create_super_admin.sql`. It signs in as `superadmin@yourcompany.com` /
`ChangeMe@123`; edit the email first if you want, and change the password after the first
sign-in. Another option is to run `UPDATE users SET role='super_admin' WHERE email='you@company.com';`.

**5. Tests**

```powershell
cd backend;  python tests\test_super_admin_console.py   # 59 checks
cd frontend; npm test
```

## Push your changes

The repository must be **private**: it holds employee data structures, and earlier commits
contained real payslip PDFs. Before the first push of this release, run `cleanup_repo.ps1`
once. It stops tracking the committed PDFs and the `venv312` folder.

```powershell
git status                       # review what changed
git add -A
git commit -m "Describe the change"
git push origin main
```

Never commit `.env`, anything under `backend/app/static/uploads/` or `private_uploads/`, or a
virtualenv; `.gitignore` already excludes them.

## Deploy / update the Ubuntu server

The live site, `hrms.anametaiot.com`, is the React build served by Nginx, with `/api` and
`/static` proxied to Gunicorn running `backend/run:app`. Replace `/var/www/hrms-anametaiot`
and the service name `hrms` below with your real values. These commands find them:

```bash
sudo systemctl list-units --type=service | grep -iE "hrms|gunicorn"   # service name
sudo ss -ltnp | grep -E ":5000|:5174"                                 # backend port
grep -rn "hrms.anametaiot.com" /etc/nginx/sites-enabled/              # nginx site file (root + proxy_pass)
```

**Every update, in this order:**

```bash
# 1. Back up the database
mysqldump -u <db_user> -p anametaiot_hrms > ~/hrms_backup_$(date +%F_%H%M).sql

# 2. Get the code
cd /var/www/hrms-anametaiot
git status                        # must be clean; stop if the server has local edits
git pull origin main

# 3. Database migrations BEFORE restarting (phpMyAdmin Import works too)
mysql -u <db_user> -p anametaiot_hrms < backend/migration_super_admin_console.sql
mysql -u <db_user> -p anametaiot_hrms < backend/migration_contract_payroll.sql   # v1.1.0

# 4. Backend
cd backend && source venv/bin/activate
pip install -r requirements.txt
sudo systemctl restart hrms
curl -s http://127.0.0.1:5000/api/health         # use your port

# 5. Frontend
cd ../frontend
npm install
npm run build                                     # -> frontend/dist
# only if nginx "root" is NOT frontend/dist:  sudo rsync -a --delete dist/ <nginx-root>/
sudo nginx -t && sudo systemctl reload nginx
```

**If it fails:** `sudo journalctl -u hrms -n 100 --no-pager` shows the backend error. To roll
back, run `git checkout <previous-commit>`, restart the service and rebuild the frontend. The
database migrations are additive, so the old code keeps working on the new schema.

**First-time server setup (Gunicorn as a service):**

```ini
# /etc/systemd/system/hrms.service
[Unit]
Description=HRMS backend
After=network.target mysql.service

[Service]
User=www-data
WorkingDirectory=/var/www/hrms-anametaiot/backend
EnvironmentFile=/var/www/hrms-anametaiot/backend/.env
ExecStart=/var/www/hrms-anametaiot/backend/venv/bin/gunicorn -w 4 -b 127.0.0.1:5000 run:app
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now hrms
```

Nginx: serve `frontend/dist` with `try_files $uri /index.html;`, and proxy **both** `/api/`
and `/static/` to `http://127.0.0.1:5000`. Uploaded resumes, documents and job-post images are
served from `/static/uploads/...`. Set a long random `INTERNAL_TASK_SECRET` in `.env` for the
cron jobs described further down.

## Contract users (v1.1.0)

Contract users (role **Contract Employee**) have **no attendance and no leave**. Everything else
they need is in one short menu: Dashboard, Payslips, Announcements, Insurance, End of Engagement
and My Profile.

**Paying them — Payroll → Contract Payroll** (Finance & Accounts, Operations, Super Admin, and
Managers for the contract users who report to them):

1. Pick the month. Type each person's *working days* and *days worked*, or **Download Excel
   template**, fill it in and **Import Excel** (every row is checked; nothing is saved until you
   confirm). *Paid days* default to days worked and *LOP* to working − paid; fill them only to override.
2. **Generate drafts** — a draft payslip and PDF per person, using their salary structure and the
   entered days (LOP amount = monthly gross × LOP days ÷ days in the month).
3. Check the PDFs, select the rows and **Publish selected**. The contract user is notified and
   can download it. Nothing is ever published automatically.

Contract users are left out of the regular **Generate Payslips** run and the company batch (they
would otherwise get a zero-pay slip, as they have no attendance). Published payslips are locked on
this screen; corrections go through Payslip Management, which keeps a revision.

**Leaving — End of Engagement:** the contract user gives a last working day and a reason. Their
Manager (or HR Operations if they have none) approves or rejects it from **Resignation → Contract
Exits**, or from the Super Admin Approvals Inbox. Approval sets the status to *notice period*;
HR removes the login after the last day as for any leaver.

**Vendor placements:** when a contract placement creates the login, you can now also choose the
Manager who prepares their days and the payroll company.

Database: import `backend/migration_contract_payroll.sql` (two new tables; safe to re-run, no
existing data is touched).

## Super Admin & Admin Console

- **Full access:** Super Admin passes every role check, in the API (`roles_required`) and in the UI
  (`ProtectedRoute`, `hasRole`). The sidebar shows all 15 modules plus **Admin Console**.
- **Nothing waits on approval:**
  - Super Admin sees records in every status, including draft and unpublished payslips.
  - Offers have **Approve & send**, and vendor invoices have **Approve & mark paid**.
  - Super Admin's own job posts are approved when they are created.
  - Super Admin can decide their own leave and correct their own attendance (audited).
  - The approval chain for every other role is unchanged.
- **Every table** uses `SmartTable` (`frontend/src/components/SmartTable.jsx`):
  - search over all rows;
  - sorting that understands numbers, ₹ amounts and dates (shift-click adds a second sort);
  - 10/25/50/100/All rows per page;
  - text that wraps inside cells, with the header fixed while scrolling;
  - a column picker and a mobile card layout;
  - **Export view / Export all** as .xlsx.

  For a new table, write `<SmartTable className="data-table">` in place of `<table>`. Add
  `plain` for editor tables that contain inputs.
- **Admin Console tabs:**
  - Command Centre;
  - Approvals Inbox;
  - Users & Access: role changes, delegated permissions, password reset, unlock, sign out
    everywhere, bulk actions, and read-only **View as**;
  - Roles & Permissions matrix;
  - Audit Log;
  - Organisation & Policies;
  - Settings & Security: the 2FA setup, the Super Admin limit and the lockout rules;
  - System Health.
- **Guard rails:**
  - The last Super Admin can't be demoted or removed, and at most 3 can exist (configurable).
  - Granting Super Admin, bulk deactivation and "sign out everyone" ask for your password
    again.
  - Role changes and sign-outs apply immediately (`users.token_version`).
  - An account locks after 5 failed sign-ins.
  - Optional authenticator-app 2FA, which can be made mandatory for Super Admins.
  - Every write and download is recorded in `audit_logs`.
- **Schema:** `backend/migration_super_admin_console.sql`. It adds 6 `users` columns plus the
  `audit_logs`, `org_settings` and `impersonation_sessions` tables.
- **API:** `/api/admin/*` (Super Admin only) and `/api/auth/2fa/*`.

---

## 1. Database setup (MySQL — root / no password)

```bash
mysql -u root < backend/schema.sql
```

This creates the `anametaiot_hrms` database and every table (including the
recruiter/mock-test/screening and leave-entitlement audit tables below). The backend can also auto-create tables via
`python seed.py` if you'd rather skip this step — `schema.sql` is auto-generated from the
SQLAlchemy models via `python -c "from sqlalchemy.schema import CreateTable; ..."`, so it
always matches what `db.create_all()` produces.

For an existing database, run `mysql -u root anametaiot_hrms < backend/migration_attendance_regularization.sql`
to add the regularization request history table and backfill this month's existing submissions.
Also run `mysql -u root anametaiot_hrms < backend/migration_attendance_work_rules.sql` to add the
configurable check-in buffer (defaults to 10 minutes) and manager edit-time audit details.

Attendance uses the company timezone configured by `COMPANY_TIMEZONE` (default `Asia/Kolkata`).
Existing attendance `DATETIME` values are stored as naive UTC; the application converts them
for company-local attendance dates, arrival rules, screens, and exports. No data migration is
needed for timezone support.

For an existing database, also run
`mysql -u root anametaiot_hrms < backend/migration_leave_balance_backfill.sql`
to create this year's missing per-employee leave balances and include approved leave already
recorded in request history, and reconcile current-year usage with approved requests. The
existing leave schema already stores annual allocations and usage; no table alteration is needed.

For an existing database, run
`mysql -u root anametaiot_hrms < backend/migration_leave_entitlement_audit.sql`
to create the audit table used by manager leave-entitlement changes.

For an existing database, run
`mysql -u root anametaiot_hrms < backend/migration_leave_review_history.sql`
to preserve prior leave decisions and record subsequent reapprovals for auditing.

For an existing database, run:

`mysql -u root anametaiot_hrms < backend/migration_fresh_announcements.sql`

to extend the existing announcements table for audience targeting, scheduling, expiry, and soft deletion. Announcements can optionally have no expiry and remain visible until archived. Legacy announcement records and their audience visibility are preserved. Birthday feeds use Asia/Kolkata dates; February 29 birthdays are observed on March 1 in non-leap years and are generated dynamically without storing birthday announcement rows.

For poll management on an existing database, run:

`mysql -u root anametaiot_hrms < backend/migration_poll_management.sql`

This adds poll, option, and vote tables linked to existing users. The unique poll/user constraint prevents duplicate votes; poll options with votes cannot be removed.

For an existing poll installation, add scheduled publishing with:

`mysql -u root anametaiot_hrms < backend/migration_poll_scheduling.sql`

Poll end dates can be left empty by selecting **No Expiry Date**; those polls remain open until an administrator closes them. Scheduled polls are published by the protected internal endpoint and are also activated on poll-list/dashboard reads:

```cron
* * * * * curl --fail --silent --show-error -X POST http://127.0.0.1:5000/api/polls/internal/publish-scheduled -H "X-Internal-Secret: YOUR_INTERNAL_TASK_SECRET"
```

Configure the cron job with the same protected `INTERNAL_TASK_SECRET` as the application. Schedule and poll times use the existing Asia/Kolkata input convention and are stored as UTC timestamps. Poll management uses server-side title/status filtering and pagination; administrators can export the complete result set, including individual responses, as a PDF.

To enable republishing closed polls while retaining round-by-round results, run:

`mysql -u root anametaiot_hrms < backend/migration_poll_rounds.sql`

Existing votes are assigned to round 1; each subsequent republish archives the prior poll/options/eligibility snapshot and starts a new vote round.

For the leave-management redesign, apply `migration_leave_redesign.sql` once to each existing database before deploying the updated application. It adds leave duration, classification, and reminder-acknowledgement columns and maps legacy Earned/Annual Leave to Paid Leave without deleting leave requests or balances. Untouched legacy default allocations are normalized to 6 Paid, 0 Casual, and 0 Sick days; used days and manager-customized allocations are preserved. The application cannot load leave requests or balances against an older schema.

**Leave types: Sick Leave and Casual Leave.** After the redesign, import
`backend/migration_leave_sick_rename.sql` (back up first; safe to re-run). It changes the leave
types to two:
- **Sick Leave** is the former Paid Leave with the same id, balances, entitlements and rules:
  6 days a year, balance-based, no salary deduction, usable after three months of service.
- **Casual Leave** is unchanged: no limit, and it counts as absence (salary deduction).

The old Sick Leave type ("approve as Paid or Casual") is removed:
- Requests approved as Paid move to Sick Leave; requests approved as Casual (or unclassified)
  move to Casual Leave, so every past month's pay stays the same.
- Pending, rejected and cancelled requests move to Sick Leave.
- Each moved request gets a "Was Sick Leave" note in its review history.

Every rule reads the new `leave_types.category` column (`sick` / `casual`), never the type's
name, so HR can rename a type without changing how it behaves. The backend will not start until
this migration has been imported.


For company-specific payroll and reusable salary structures, back up an existing database
and apply these migrations in order, only if their schema changes are not already present:
`backend/migration_company_specific_payslips.sql`,
`backend/migration_reusable_salary_structures.sql`, then
`migration_payslip_management.sql`, and
`backend/migration_salary_template_arrears.sql`, then
`backend/migration_salary_template_arrears_by_employee.sql`, then
`backend/migration_transport_allowance_percentage.sql`, then
`backend/migration_salary_template_deduction_visibility.sql`. Existing employees are assigned to Acknowledger First
Pvt Ltd (AFPL) by the company migration; Finance and Operations can manage assignment across
the three supported companies. The shared `/payroll` page provides the salary-structure
editor and generated-payslip management. Finance & Accounts and Operations can assign
employees, update authorized CTC values, generate, edit, publish, and download payslips;
backend routes enforce those permissions independently. Employees and other read-only roles
can access only the payslips allowed by their role and employee scope.
Annual CTC can also be added, edited, or cleared from an employee's details by HR Operations,
Super Admin, Manager (direct reports only), Finance & Accounts, and Operations; these CTC-only
permissions do not grant Finance or Operations broader employee-edit access. Configure
`PAYSLIP_FOLDER` to a private, durable directory in production. Optional company address
placeholders can be configured with `ANA_META_IOT_ADDRESS`, `ACKNOWLEDGER_FIRST_ADDRESS`,
and `VKALPA_INNOVATIONS_ADDRESS`. Template arrears are limited to one selected employee and
payroll month. The application does not run these migrations automatically.
The transport allowance migration adds an optional percentage to salary templates; existing
flat transport amounts and payslip records are preserved.
The deduction-visibility migration adds per-template preferences for Employee PF, Insurance,
Professional Tax, TDS, Employer PF, and Absent. Existing templates default to displaying all
six deductions; PDF and Excel views hide only unchecked component rows while preserving payroll
calculations and totals.
Salary structure publishing and republishing is tracked per employee; the employee's last
published template values are stored in the existing salary-structure overrides and used for
future payslips. Existing payslip records are not changed, and this feature requires no migration.

For employee self-service location, apply
`backend/migration_employee_profile_details.sql` before deploying the updated application.
The existing `migration_payslip_management.sql` adds the PAN, bank account name/number,
and employment category columns used by employee profiles and onboarding.

## 2. Backend (Flask API)

```bash
cd backend
python3 -m venv venv          # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env              # already defaults to root / no password / localhost
python seed.py                    # creates tables (if not already) + 1 demo user per role
python run.py                     # runs on http://localhost:5174
```

`seed.py` also loads a ready-to-use **100-question Java mock test template** (see
`seed_data/java_questions.py`) owned by the demo Recruiter, so the Mock Tests tab has real
content immediately instead of an empty question list — split it into more templates or add
more topics anytime from the UI.

**Demo logins** (password for all: `Welcome@123`). In the seed data, **everyone reports to
the Manager** — sign in as Manager to see the whole team and try onboarding, or as any other
role to see their own scope:

| Role | Email |
|---|---|
| Super Admin | create with `create_super_admin.sql` (see "Run locally") |
| Manager | manager@anametaiot.com |
| Contract Employee | contract@anametaiot.com |
| HR Operations | hrops@anametaiot.com |
| Finance & Accounts | finance@anametaiot.com |
| Operations | operations@anametaiot.com |
| HR Recruiter | recruiter@anametaiot.com |
| Employee | employee@anametaiot.com |

### Optional integrations (recruitment features work fully without these)

Set these in `backend/.env` to unlock real external behavior instead of the built-in
fallback. Nothing breaks or needs code changes if you leave them blank:

| Variable | Unlocks | Without it |
|---|---|---|
| `ANTHROPIC_API_KEY` | Real AI grading of mock-test subjective answers + real screening-call summarization/classification | Falls back to a labeled heuristic grader/classifier |
| `TWILIO_ACCOUNT_SID` / `TWILIO_AUTH_TOKEN` / `TWILIO_FROM_NUMBER` | Real AI voice-bot screening calls | Calls are simulated (clearly labeled `[SIMULATED]` in the transcript) so the Yes/No/Neutral flow, reschedule loop, and call history all still work end to end |
| `LINKEDIN_API_TOKEN` | Real one-click LinkedIn job posting | Endpoint responds with a clear "not configured" status — requires a LinkedIn Talent Solutions partnership, which is a business step outside this codebase |
| `NAUKRI_API_TOKEN` | Real one-click Naukri job posting | Same — requires a Naukri RMS corporate account |
| `VENDOR_AGREEMENT_FOLDER` | Private directory for uploaded vendor agreements | Uses `backend/app/private_uploads/vendor_agreements` |
| `INTERNAL_TASK_SECRET` | Authenticates scheduled internal maintenance requests | Uses the development-only default; set a long random value in production |

## 3. Frontend (React)

```bash
cd frontend
cp .env.example .env
npm install
npm run dev                       # runs on http://localhost:5173, proxies /api to :5174
```

Open `http://localhost:5173` and sign in with any demo login above.

Candidates take mock tests at a public, no-login link: `http://localhost:5173/test/<token>`
(the token comes from the assignment created in the Mock Tests tab).

## 4. Production build

```bash
cd frontend && npm run build      # outputs static build to frontend/dist
cd backend  && gunicorn -w 4 -b 0.0.0.0:5000 run:app
```

Serve `frontend/dist` behind Nginx (or any static host) pointing `/api` **and `/static`** at
the Gunicorn backend — uploaded resumes, employee documents, and generated job-post images
are served from `/static/uploads/...`, so it needs the same reverse-proxy rule as `/api` or
those links will 404 against the frontend host instead of reaching Flask.

## 5. Running the backend test suite

```bash
cd backend
python tests/test_super_admin_console.py
python tests/test_recruiter_features.py
python tests/test_leave_requests.py
```

An end-to-end smoke test (in-memory SQLite) covering job approval, candidate sourcing,
duplicate detection, verification + self-verify rights + re-validation timing, screening
calls, mock tests (assign/take/grade/rank/retest), panel interviews, offers, hire→employee
conversion, and recruiter performance reporting — with explicit RBAC checks (asserting the
right roles get 403'd, not just that the right roles succeed).

---

## What's included

**Backend** (`backend/`)
- JWT auth with role claims + `roles_required()` RBAC decorator on every sensitive route
- **Attendance** — clock in/out (blocked server-side for Contract Employee), daily/monthly
  history, team view for Manager/HR Operations/Operations, regularization approval and a
  maximum of five regularization requests per employee per month
- **Leave** — apply from today or a future date on the attendance calendar (or Leave page),
  track pending requests, and let Managers review their direct reports' requests from the Leave
  page with team request totals, balance summaries, history filters, approval comments, and
  team-scoped annual entitlement editing; default-only policy changes affect future allocations,
  while team and individual edits apply to current-year balances and are audit logged;
  approved requests automatically deduct annual leave, cancellation restores it, and employees
  can see entitlement, approved leave taken, and remaining balances on their dashboard. Managers
  can view direct reports' balances; HR Operations and Super Admin can view any employee's.
- **Employees** — directory, search; HR Operations can onboard/edit anyone, a **Manager can
  onboard and edit their own direct reports** (their `manager_id` is forced server-side —
  a Manager can never create or edit someone outside their own team)
- **Documents** — every employee has their own document locker (academic documents,
  experience documents, relieving letter). Visible to the owner, their Manager, and HR
  Operations. Contract Employees' entire scope is this plus Payroll.
- **Payroll** — reusable, company-specific salary structures with employee assignment,
  CTC-based earnings, individual overrides, attendance-aware payroll generation, auditable
  payslip revisions, and three branded PDF templates. Finance & Accounts and Operations
  manage salary structures and payslips; employees see only their own published payslips,
  while other read-only roles are limited to published payslips in their permitted scope.
- **Recruitment** — the full pipeline: Applied → Auto-Validated → Verified → Screening Call →
  Mock Test → Interview → Offer → Hired/Rejected. See the dedicated section below.
- **Vendor Management** — under Finance & Accounts (with Manager approval oversight, and
  HR Operations having full org-wide control). See the dedicated section below.
- **Announcements** and **Assets** (laptops, ID cards, SIMs) for HR Operations / Operations
- **Dashboard** — role-tailored summary stats (`/api/dashboard/summary`) plus a dedicated
  Recruiter Performance endpoint (`/api/dashboard/recruiter-performance/<id>`) for Manager/Admin

**Frontend** (`frontend/`)
- Role-aware sidebar navigation (`src/config/roles.js` controls what each role sees) — Manager
  now also has Recruitment access (job approval, verification, feed, performance)
- Every page reflects the RBAC rules the backend enforces — e.g. Contract Employee never sees
  a clock in/out control; only HR Operations sees "Add Employee"
- Brand theme sampled from the actual AnametaIOT logo — navy/blue sidebar, orange primary
  actions, green success states (`src/styles/theme.css`)
- Built and verified with `npm run build` — no errors
- Public, unauthenticated mock-test-taking page at `/test/:token`

### Recruitment in depth

Everything below is implemented server-side with full RBAC, an audit trail, and passing
tests — not a mockup. This is the same feature set documented in `Recruiter-Specifications.pdf`.

- **Job requisitions** — draft → Manager/Admin approval → open; clone an existing posting;
  auto-generate a branded, shareable job-post image (real Pillow rendering, no template
  assets required); one-click post to LinkedIn/Naukri (wired end-to-end, needs real API
  credentials — see the table above)
- **Candidate sourcing** — single add with resume upload, or bulk import via Excel with a
  preview-then-confirm step (nothing is created silently); company-wide duplicate detection
  by normalized email/phone, with an explicit "link as new application" choice rather than
  a silent block or silent merge. Candidates carry a **skills** tag list, shown as chips in
  the list view alongside one-tap **Call / Message / Email** quick actions.
- **Two-tier verification** — automatic format/duplicate/external-cross-check validation on
  every new candidate, plus manual verification restricted to Admin, the recruiter's own
  Manager, or the recruiter themself *only if their Manager has granted self-verify rights*
  (`POST /api/recruitment/recruiters/<id>/self-verify`, Manager-only, own reports only)
- **Periodic re-validation** — each recruiter has a Manager-configurable re-validation
  interval (`revalidation_interval_days` on their user record); the verify action is
  server-side locked until that interval elapses, then reopens automatically
- **AI screening calls** — Twilio-based voice-bot calling with Yes/No/Neutral outcome
  classification (real via Anthropic if configured, heuristic fallback otherwise); a
  Neutral (or manually chosen) outcome reschedules for another attempt
- **Mock tests** — recruiter builds a template (topics, complexity, duration, passing
  threshold, MCQ + subjective questions), assigns it to verified candidates via a public
  no-login access-token link, answers are auto-graded (MCQ directly, subjective via AI/
  heuristic), rankings are computed per mock test (not per job, not global), and retesting
  is recruiter-assigned only
- **Interviews** — panel interviews (multiple interviewers per round), conflict checking
  against each interviewer's existing schedule, reschedule/cancel with a required reason
- **Offers** — draft → submit for approval → Manager/Admin approve/reject → send →
  candidate accepts/declines, feeding the candidate's stage automatically
- **Hire → Employee handoff** — one action pre-fills a new Employee record from the
  candidate + accepted offer; prevents converting the same candidate twice
- **Recruiter performance** — Manager/Admin-only view combining audit-trail-derived metrics
  (candidates added, interviews scheduled, conversion rate) with the recruiter's *existing*
  attendance data — no separate login-tracking system was built, by design

### Vendor Management in depth

Recruitment vendors (staffing agencies who supply manpower for a service fee) — real PDF
parsing, real invoice generation, tested against actual sample agreements and invoices.

- **Agreement upload & parsing** — upload a signed agreement PDF; the vendor's identity,
  effective dates, notice/confidentiality/feedback terms, and the **entire role-wise fee
  table** (role name, service fee %, replacement window, billable-after-tenure days) are
  read automatically. The fee table is parsed deterministically from the PDF's actual table
  structure (not guessed by AI) — these are money numbers, so a hallucinated percentage
  would be a real financial risk. Free-text fields fall back to AI assistance only when the
  regex genuinely can't find them, and every field is shown for review/edit before anything
  is saved — nothing is ever auto-committed from a parse.
- **Vendor matching** — if the agreement's vendor matches an existing one (by name), it's
  added as a new agreement on that vendor's record (supports renewals over time). If it's
  new, a **New Vendor** form appears pre-filled from the parsed data, with an explicit
  Add button — never silently created.
- **Hiring & rate cards** — a hired person is assigned to a vendor's specific rate-card role
  (e.g. "Telesales Executive — 7.55%"), starting a tenure clock. **Payroll starts
  automatically** — a starter salary structure is created from the CTC the moment someone is
  assigned, so Finance doesn't have to remember a manual first step (they can still refine
  the Basic/HRA/etc. breakdown afterward from the Payroll page).
- **Billing** — once a hire's tenure period completes (per the agreement's terms, e.g. 60
  days), it becomes billable. Generating an invoice computes each billable hire's fee
  (CTC × fee%), applies CGST+SGST (same state) or IGST (different state) based on the
  vendor's and company's configured state, and produces a **real PDF** (pure-Python via
  reportlab — no external binary needed) matching a professional tax invoice layout:
  letterhead, particulars table, GST breakdown, amount in words (proper Indian lakh/crore
  number-to-words), bank details, and declaration.
- **Approval workflow** — Draft → Pending Approval → Approved → Paid, mirroring the same
  pattern as job requisition and offer approval elsewhere in the app. Finance generates and
  submits; **Manager or Admin approves** (Finance cannot approve its own invoice); Finance
  marks paid once settled. A rejected invoice frees its hires back up to be re-billed.
- **Replacement handling** — if a vendor-supplied hire needs replacing within the
  agreement's replacement window, one action marks the original as replaced and creates
  the replacement under the same vendor/role, preserving the billing history.
- **Company Settings** — AnametaIOT's own details (name, address, GSTIN, PAN, state) used
  as the "Buyer" block on every generated invoice — editable by HR Operations.

### Payroll, extended

- **Salary Templates** — Finance defines a reusable earnings/deductions split once (e.g.
  "Standard Employee": 50% Basic / 20% HRA / 20% Special / 10% Other, 6% PF, ₹200 PT) and
  applies it to any employee's CTC instead of typing flat numbers every time. Applying a
  template computes each component from the CTC and writes it straight into that
  employee's salary structure. Finance can also save per-template deduction visibility for
  payslip previews, downloads, and exports without changing the calculated deductions or totals.
- **Company-specific payslip PDFs** — Ana Meta IoT, Acknowledger First Pvt Ltd, and Vkalpa
  Innovations have separate branded A4 layouts with itemized earnings and deductions,
  dynamic Component and Amount columns without percentage descriptions, a combined Payroll
  Cycle field, aligned totals, net-pay totals, and amount in words. Generated and uploaded
  files are stored privately and downloaded through an authenticated endpoint.

### The recruiting-for-vendors model

This is the core business model the recruitment and vendor modules are actually built
around: AnametaIOT's own recruiters source candidates both for AnametaIOT itself **and**
for client companies (vendors) — recruiting-as-a-service, the same relationship shown in
this project's original sample agreements/invoices. Two things had to stay cleanly
separated for this to work, and both are now enforced at the data model level, not just
in the UI:

- **Internal Hiring vs. Client Requisition** — every job posting now has a
  `requisition_type`. "Internal" is AnametaIOT's own hiring, completely unchanged from
  before. "Client" requires picking which vendor the requisition is for, and every
  candidate sourced against it is tagged accordingly — filterable everywhere (Jobs, All
  Candidates, exports) so the two pipelines are never visually or functionally mixed.
- **Direct vs. Contract placement** — once someone is placed with a vendor
  (`vendors/hires`), the placement is one of two types:
  - **Direct** — they join the vendor's own payroll entirely. No AnametaIOT account is
    ever created for them; they will never appear in the Employees directory.
  - **Contract** — still placed with (and working for) the vendor, but a narrow internal
    login is created (role: **Contract Employee**, which already existed for exactly this
    scope) purely so they can access their Documents and Payroll inside this tool. This
    does not make them an AnametaIOT employee in any other sense.
- **Billing follows the placement type** — a **one-time** fee (the original tenure-gated
  flow, unchanged) for direct hires, or a **continuous monthly** fee for contract
  placements, computed as CTC/12 × the rate-card fee %, generated via a separate
  "Generate Monthly Invoice" action and guarded against ever double-billing the same
  month twice.
- **All Placements** — a dedicated, vendor-agnostic list of everyone ever placed with any
  vendor (`/all-placements`), completely separate from both the internal Employees
  directory and the Candidates recruiting pipeline. Same search/filter/sort/CSV pattern
  as All Candidates.
- **Downloads** — CSV export is now available on All Candidates, per-job Candidates, and
  All Placements. These go through an authenticated blob download (`utils/download.js`)
  rather than a plain link, since the JWT lives in `localStorage`, not a cookie — a plain
  `<a href>` to a protected endpoint would silently fail.

### Vendor management

- **Combined vendor and agreement form** — create the vendor, company association,
  agreement terms, role rate card, and PDF in one submission (`POST
  /api/vendors/create-with-agreement`). The transaction rolls back associated records and
  removes the newly uploaded file if database creation fails. Hires and invoices remain
  available in vendor details after the vendor is saved.
- **Vendor directory and agreement management** — search and filter the directory, view
  company, vendor and agreement expiry details, and securely download agreement PDFs.
  HR Operations can edit vendor details and delete eligible vendors. Finance & Accounts
  and Operations can create vendors and manage agreements, but cannot edit existing
  vendor details or delete vendors. Managers are view-only. Other roles are denied.
  Vendors with agreements, hires, invoices, or client requisitions cannot be permanently
  deleted; the endpoint explains the dependencies and preserves associated files.
- **Company choices** — `GET /api/vendors/companies` lists the initial legal entities.
  Selecting “Add another company” saves the new company and vendor association as part of
  the combined creation transaction.
- **Expiry reminders** — one calendar month and seven calendar days before an active
  agreement expires, the daily external scheduler sends duplicate-safe Expo push reminders
  to active HR Operations, Finance & Accounts and Operations users. Attempt history is
  stored in `vendor_agreement_reminders`; reminder keys include the expiry date, so changing
  the agreement expiry produces a new reminder schedule. Failed sends can be retried.

The reminder-history, company-association, and mobile notification inbox structures require manual migrations. Do not
edit either schema snapshot or run these against an unintended database:

```bash
cd backend
mysql --host=localhost --port=3306 --user=root --password anametaiot_hrms < migration_vendor_agreement_reminders.sql
mysql --host=localhost --port=3306 --user=root --password anametaiot_hrms < migration_vendor_companies.sql
mysql --host=localhost --port=3306 --user=root --password anametaiot_hrms < migration_app_notifications.sql
```

Use the configured database host, user and database name in production; MySQL prompts
for the password. Agreement documents are stored in the private `VENDOR_AGREEMENT_FOLDER`;
set it to writable, persistent deployment storage (not an ephemeral developer/container
filesystem) and back it up separately. Existing agreement paths under
`/static/uploads/vendor_agreements/` remain readable through the authorized download
endpoint, and direct static access to that folder is blocked.

Configure one external scheduler (for example, cron) to call the reminder endpoint daily.
Date calculations use the configured company timezone; no scheduler is started inside Flask,
so this works with multiple Gunicorn workers:

```cron
30 9 * * * curl --fail --silent --show-error -X POST http://127.0.0.1:5000/api/vendors/internal/agreement-expiry-reminders -H "X-Internal-Secret: YOUR_INTERNAL_TASK_SECRET"
```

Keep the secret in the scheduler's protected environment/configuration rather than in
source control. Expo push delivery requires the existing `EXPO_PUSH_ENABLED` setting and
registered device tokens.

### Manager-facing employee management

- Clicking an employee in the **Employees** directory now opens a detail view with their
  **performance snapshot** (attendance, leave usage, and recruiting stats if they're a
  recruiter), **editable info** (name, phone, designation, role), and **roles &
  permissions** — scoped to a Manager's own direct reports, or anyone for HR Operations.
- **Permissions system** — a Manager can extend specific approval capabilities (approving
  candidates/offers, job postings, or vendor invoices) to an individual employee without
  changing their base role — e.g. letting a trusted senior team member approve offers
  without making them a Manager. This is additive: every existing role-based approval path
  still works exactly as before; a granted permission only adds access, never removes it.
  See `PERMISSION_CATALOGUE` in `app/models/permission.py` to add more grantable
  permissions the same way.

## Extending this

- Payroll currently covers PF/ESI/PT/TDS as flat configurable amounts per employee. Slab-based
  statutory calculation (e.g. auto PF at 12% of Basic capped at ₹15,000) can be added in
  `backend/app/routes/payroll.py`.
- LMS/training and formal exit-management workflows aren't included yet — the `Asset` and
  `Candidate` models are the closest analogues and can be extended the same way.
- Mock test proctoring (tab-switch detection, webcam monitoring) was deliberately left out —
  see `Recruiter-Specifications.pdf` Section 11 for why, and add it behind the existing
  `MockTestAssignment` model if it becomes necessary.
- Employee referral bonus payout isn't wired into Payroll yet — `Candidate.referral_bonus_status`
  is tracked but there's no automated payout step; Finance & Accounts would action it manually
  for now.
- Vendor agreement parsing is built for the "Agreement for Permanent Recruitment" template
  format (party names, effective date range, and a Details/Role/Role fee table). A
  differently-structured agreement will still be readable and editable in the upload
  preview, but may need more manual correction — the parser degrades gracefully rather than
  failing, since every field is reviewed before saving regardless.
- Vendor invoices currently only generate PDFs; they are not automatically emailed to
  vendors.
