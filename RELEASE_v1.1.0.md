# HRMS v1.1.0 — Contract Users

Builds on v1.0.8. Existing features, data and workflows are unchanged. Contract users get their
own payroll path and a short exit request.

## Deploy

1. Back up the database.
2. Import **`backend/migration_contract_payroll.sql`** in phpMyAdmin or MySQL Workbench. It adds two
   new tables, `contract_payroll_days` and `contract_exit_requests`. It is safe to run more than once
   and does not change existing data.
3. Copy the changed files, rebuild the frontend (`npm run build`) and restart the backend.

## What's new

**Contract Payroll** (Payroll → Contract Payroll)
- Who can use it: Finance & Accounts, Operations and Super Admin see every contract user. Managers
  see only the contract users who report to them.
- Days for each person and month can be typed in or imported from an Excel template. Every row is
  checked before anything is saved.
- Validation checks:
  - each person is a contract user, active, and in your scope;
  - nobody is listed twice;
  - days fit within the month, and days worked are no more than working days;
  - the month isn't already published.
- **Generate drafts** builds draft payslips and PDFs from the entered days. People who still need a
  company, salary structure or CTC are listed with the reason, and nothing is generated for them.
- **Publish selected** is a manual step. Each person is notified when theirs is published.
- Rows with a published payslip are locked. Corrections still go through Payslip Management, which
  keeps a revision.

**Regular payroll**
- **Generate Payslips** and the company batch now skip contract users and say why. They used to
  produce a zero-pay draft, because contract users have no attendance and every working day
  counted as loss of pay.
- Payslip Management marks contract users as "Contract Payroll" instead of offering Generate for them.

**Contract user experience**
- A new dashboard shows the latest payslip, net pay, published payslips, active insurance policies,
  announcements and the status of any exit request. The clock-in widget, which contract users
  could never use, is gone.
- **End of Engagement**: the contract user enters a last working day and a reason. They can
  withdraw the request while it's pending.
- Menu: Dashboard, Payslips, Announcements, Insurance, End of Engagement, My Profile.

**Approvers**
- A **Resignation → Contract Exits** tab for Managers (their own contract users), HR Operations and
  Super Admin. It has filters and an export. Rejecting needs a reason.
- Approving sets the status to *notice period*. Rejecting or withdrawing sets it back to *active*.
- In the Super Admin Approvals Inbox, contract exits can be approved or rejected directly. They're
  also counted in Command Centre.
- System Health has a new check: contract users with no published payslip for last month.

**Vendor placements**
- A contract placement that creates a login can now also set the Manager who prepares the person's
  days and their payroll company. When a placement is replaced, these carry over from the person
  being replaced.

## Fixes found along the way
- The Dashboard recruiter panel crashed when there were recent stage changes, because of a missing
  date helper import.
- The `callout` and `chip` styles were used across the app but never defined. Notices, warnings and
  status chips now render properly, including in vendor details, bulk import and Remove Employee.

## Checks
- Backend: a new `tests/test_contract_user.py` with 49 checks. Every existing test gives the same
  result as on v1.0.8.
- Frontend: `npm test` passes 39/39 and `npm run build` is clean.
- The migration was imported on MariaDB twice, on an empty database and on one with data. Existing
  rows were kept.
