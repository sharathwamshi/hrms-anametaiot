# Super Admin Build — release notes and deployment

## What this release adds

**Super Admin sees and does everything**
- One rule in the role checks: Super Admin passes every role gate, backend and frontend.
- The sidebar now has all 15 modules plus a new **Admin Console**. The new items are Payslips, Recruitment, All Candidates, Recruiters, Vendors and All Placements.
- Full access to Payroll (payslips in every status, CTC, salary structures), Recruitment, Offers, Mock tests, Vendors (agreements, hires, invoices), Placements, the recruiter overview, and converting a candidate to an employee.
- Leave "Team Leave" tools (entitlements, team requests, balances) cover the whole organisation for Super Admin.

**Nothing depends on approval**
- Super Admin sees records in every status. This includes draft and unpublished payslips and pending job posts, offers and invoices.
- **Approve & send** for offers and **Approve & mark paid** for vendor invoices work in one step.
- Job posts that Super Admin creates are approved when they are created.
- Super Admin can decide their own leave and correct their own attendance. These actions are audited.
- Super Admin can act on any resignation stage and any withdrawal.
- The Approvals Inbox (in the Admin Console) shows every pending decision across modules, with Approve, Reject and Open buttons.
- Other roles keep their existing approval chain unchanged.

**Every table: search, sort, wrapping, pagination, export**
- A new `SmartTable` component is used on all 50 tables:
  - search across all rows;
  - click-to-sort that understands numbers, ₹ amounts and dates (shift-click adds a second sort);
  - 10, 25, 50, 100 or All rows per page with a "go to page" box;
  - text wraps inside cells, and the header stays fixed while scrolling;
  - a column picker and compact rows, remembered per person;
  - on mobile, rows become cards.
- Every table has **Export view**, which downloads the current search and sort across all pages. **Export all** appears when a search or hidden columns are active. Both download .xlsx.
- Tables with editable inputs (salary structure editors, vendor role entry, reason editors) keep the same wrapping and export. They do not get search or paging, so no input is ever hidden.
- The Users and Audit Log tables page, search and sort on the server.

**Admin Console (`/admin`)**
- **Command Centre:** headcount, present today, everything pending, payroll status this month, open positions, items expiring in 30 days, and security counts.
- **Approvals Inbox.**
- **Users & Access:** server-side search and filters.
  - Per-person actions: change role, delegated permissions, reset password, sign out everywhere, unlock, reset 2FA, and read-only **View as**.
  - Bulk actions on selected people.
  - Export to .xlsx.
- **Roles & Permissions:** a matrix of what each role can do.
- **Audit Log:** every create, update and delete call, every download, sign-ins, failed sign-ins, lockouts and role changes.
  - Each entry records before/after values where relevant, the IP address and the device.
  - Filter by module, kind, result and dates.
  - Export to .xlsx.
- **Organisation & Policies:** one page that links to every organisation-wide setting.
- **Settings & Security:**
  - maximum number of Super Admins;
  - whether Super Admins must use 2FA;
  - lockout rules;
  - view-as session length;
  - your own 2FA setup by QR code;
  - "sign out everyone";
  - the history of view-as sessions.
- **System Health:**
  - data checks: no manager, unknown company, no shift, no joining date, missing last month's payslip, never signed in, locked accounts, Super Admins without 2FA;
  - record counts.

**Security**
- The last active Super Admin can't be demoted or removed. Nobody can remove their own Super Admin role.
- At most 3 Super Admins by default (configurable).
- Granting or removing Super Admin, bulk deactivation and "sign out everyone" ask for your password again.
- Role changes, password resets and force sign-out take effect immediately. Old sessions stop working on their next request; the app and mobile app no longer wait up to 12 hours.
- After 5 failed sign-ins the account locks for 15 minutes (both configurable). A Super Admin can unlock it.
- Optional authenticator-app 2FA. It can be made mandatory for Super Admins.
- Passwords, OTPs, bank account numbers, PAN and UAN are masked in the audit log.

**Bugs fixed along the way**
- Saving insurance types (a Super Admin-only screen) always crashed: `INSURANCE_TYPES` was not imported.
- Two attendance error paths crashed: `SQLAlchemyError` was not imported.

## Deploy (in this order)

1. **Back up the database** (phpMyAdmin → Export).
2. **Import `backend/migration_super_admin_console.sql`** in phpMyAdmin.
   - It adds 6 columns to `users` and 3 new tables: `audit_logs`, `org_settings` and `impersonation_sessions`.
   - It is safe to re-run and changes no existing data.
   - The two SELECTs at the end should list the 6 columns and the 3 tables.
   - **The new backend will not start until this is imported**, because the user model now reads these columns.
3. Deploy the backend code and restart it.
4. Frontend: `cd frontend && npm install && npm run build`. The install adds `qrcode`, which the 2FA setup uses. Then deploy `dist/`.
5. Sign in as Super Admin and open **Admin Console → Settings & Security** to set up 2FA.

The mobile attendance app needs no changes: login, refresh and the attendance APIs keep the same responses. Accounts that turn on 2FA have to use the web app for sign-in until the mobile app gets a code field.

## Clean up the repository (strongly recommended)

The repository is public and contains real employee files: payslip, vendor agreement and invoice PDFs. Do the following:

1. On GitHub, go to Settings → General and **change the visibility to Private**.
2. Run `cleanup_repo.ps1` from the repo root. It stops tracking the PDFs, the committed `venv312` folder and stray files; your copies on disk are kept.
3. **Purge history.** The PDFs stay in earlier commits until the history is rewritten:
   ```
   pip install git-filter-repo
   git filter-repo --invert-paths --path app/private_uploads --path app/static/uploads/payslips --path app/static/uploads/vendor_agreements --path app/static/uploads/vendor_invoices --path backend/app/static/uploads/payslips --path backend/app/static/uploads/vendor_agreements --path backend/app/static/uploads/vendor_invoices --path backend/venv312
   git push --force --all
   ```
4. **Stale copy of the backend at the repo root.** `app/`, `config.py`, `run.py`, `seed.py` and the migrations exist both at the root and inside `backend/`. The root copy is older: it has no polls, resignation or announcements. Confirm that hrms.anametaiot.com runs from `backend/`, then delete the root copy so nobody deploys the old one.

## Tests

- Backend: `cd backend && python tests/test_super_admin_console.py` (59 checks). The existing suites pass as before.
  - `test_leave_requests` and `test_super_admin_office_restriction` were updated for the new Super Admin self-approval rule.
  - Some failures were already there before this build: `test_permissions_and_payroll` (stops at "finance creates a vendor directly"), `test_web_attendance_parity`, one case each in `test_leave_editing` and `test_vendor_agreements`, and `test_vendor_management` (needs a local agreement PDF). They are unrelated to this build.
- Frontend: `cd frontend && npm test` (37 tests).

## Not in this build

- **Companies:** the company list is still hard-coded in `backend/app/utils/companies.py` and `frontend/src/config/companies.js`. The Organisation tab links to where companies are used.
- **Masking on screen:** bank account, PAN and UAN are not masked on screen for Super Admin. They are masked only in the audit log.
- **Server-side paging elsewhere:** lists other than Users and Audit Log still load the full list and then search, sort and page it in the browser. Search therefore covers every row. Very large lists (thousands of rows) would benefit from server paging later.
