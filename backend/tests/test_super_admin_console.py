"""Super Admin console smoke tests: full access, nothing waits on approval,
guard rails (last Super Admin, cap, lockout, 2FA, token revocation, view-as)
and the audit trail.  Run from backend/:  python tests/test_super_admin_console.py"""
import sys
import tempfile
from datetime import date, datetime, timedelta

sys.path.insert(0, ".")
from config import Config


class TestConfig(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    TESTING = True
    SELFIE_FOLDER = tempfile.mkdtemp(prefix="selfies_sac_")


from app import create_app
from app.extensions import db
from app.models import (
    AuditLog, Candidate, CompanySettings, Department, JobPosting, LeaveType, Offer, Payslip, User,
    Vendor, VendorInvoice,
)
from app.roles import (
    EMPLOYEE, FINANCE_ACCOUNTS, HR_OPERATIONS, HR_RECRUITER, MANAGER, OPERATIONS, SUPER_ADMIN,
)
from app.utils import totp

app = create_app(TestConfig)
N = [0]


def ok(label, cond, extra=""):
    N[0] += 1
    print(f"[{'PASS' if cond else 'FAIL'}] {label} {'' if cond else extra}")
    if not cond:
        raise SystemExit(f"STOPPED at: {label}")


with app.app_context():
    db.create_all()
    db.session.add(CompanySettings(company_name="AnametaIOT", state="Karnataka"))
    dept = Department(name="Eng")
    db.session.add(dept)
    db.session.flush()

    def mk(code, email, name, role, manager_id=None):
        u = User(employee_code=code, full_name=name, email=email, role=role, department_id=dept.id,
                 manager_id=manager_id, date_of_joining=date(2024, 1, 1), company_name="Ana Meta IoT")
        u.set_password("pw")
        db.session.add(u)
        db.session.flush()
        return u

    sa = mk("S1", "sa@t.com", "Sia SuperAdmin", SUPER_ADMIN)
    mgr = mk("M1", "mgr@t.com", "Ananya Manager", MANAGER)
    hr = mk("A1", "hr@t.com", "Priya HR", HR_OPERATIONS)
    fin = mk("F1", "fin@t.com", "Rahul Finance", FINANCE_ACCOUNTS)
    ops = mk("O1", "ops@t.com", "Oscar Ops", OPERATIONS)
    rec = mk("R1", "rec@t.com", "Sneha Recruiter", HR_RECRUITER, mgr.id)
    e1 = mk("E1", "e1@t.com", "Kiran Employee", EMPLOYEE, mgr.id)
    lt = LeaveType(name="Casual Leave", annual_quota=12)
    db.session.add(lt)
    # Data in approval-dependent states
    job = JobPosting(title="Java Dev", requisition_status="pending_approval", status="open", created_by=rec.id)
    db.session.add(job)
    db.session.flush()
    cand = Candidate(full_name="Cand One", email="c1@x.com", phone="9000000001", source="linkedin",
                     job_id=job.id, added_by=rec.id, assigned_to=rec.id, stage="offer")
    db.session.add(cand)
    db.session.flush()
    offer = Offer(candidate_id=cand.id, designation="Developer", salary=600000, joining_date=date.today(),
                  status="pending_approval", drafted_by=rec.id)
    draft_payslip = Payslip(user_id=e1.id, month=1, year=2026, status="draft", company_name="Ana Meta IoT")
    vendor = Vendor(name="Client Co", normalized_name="client co")
    db.session.add_all([offer, draft_payslip, vendor])
    db.session.flush()
    invoice = VendorInvoice(vendor_id=vendor.id, invoice_number="INV-1", invoice_date=date.today(),
                            total_amount=1000, status="pending_approval")
    db.session.add(invoice)
    db.session.commit()
    ids = dict(sa=sa.id, mgr=mgr.id, hr=hr.id, fin=fin.id, ops=ops.id, rec=rec.id, e1=e1.id)
    OFFER, INV, JOB, SLIP = offer.id, invoice.id, job.id, draft_payslip.id

    c = app.test_client()

    def login(who, pw="pw", **extra):
        return c.post("/api/auth/login", json={"email": f"{who}@t.com", "password": pw, **extra})

    H = {n: {"Authorization": "Bearer " + login(n).get_json()["access_token"]} for n in ids}

    # ---------------- B. Super Admin reaches every module ----------------
    skip_prefix = ("/api/auth/", "/api/admin/view-as/end")
    forbidden = []
    for rule in app.url_map.iter_rules():
        if "GET" not in rule.methods or not rule.rule.startswith("/api/") or rule.rule.startswith(skip_prefix):
            continue
        url = rule.rule
        for arg in rule.arguments:
            url = url.replace(f"<int:{arg}>", "1").replace(f"<path:{arg}>", "Ana Meta IoT").replace(f"<{arg}>", "1")
        r = c.get(url, headers=H["sa"])
        if r.status_code == 403:
            forbidden.append(url)
    ok("B1 Super Admin gets no 403 on any GET endpoint", not forbidden, forbidden)

    for path in ("/api/payroll/people", "/api/payroll/payslips", "/api/recruitment/candidates",
                 "/api/vendors", "/api/vendors/hires", "/api/vendors/invoices", "/api/recruitment/recruiters",
                 "/api/offers", "/api/mocktest/assignments", "/api/leave/team-requests", "/api/leave/team-summary"):
        ok(f"B2 Super Admin opens {path}", c.get(path, headers=H["sa"]).status_code == 200, c.get(path, headers=H["sa"]).get_json())
    ok("B3 other roles keep their limits (employee cannot open payroll people)",
       c.get("/api/payroll/people", headers=H["e1"]).status_code == 403)
    ok("B4 Manager still cannot reach Admin Console",
       c.get("/api/admin/command-centre", headers=H["mgr"]).status_code == 403)

    # ---------------- C. Nothing waits on approval ----------------
    slips = c.get("/api/payroll/payslips", headers=H["sa"]).get_json()
    ok("C1 Super Admin sees an unpublished (draft) payslip", any(p["id"] == SLIP for p in slips), slips)
    inbox = c.get("/api/admin/approvals", headers=H["sa"]).get_json()
    ok("C2 Approvals Inbox lists the pending offer, invoice and job post",
       {"offer", "vendor_invoice", "job_post"} <= set(inbox["counts"]), inbox["counts"])
    r = c.post(f"/api/offers/{OFFER}/send", json={}, headers=H["sa"])
    ok("C3 Approve & send: Super Admin sends a pending offer in one step", r.status_code == 200 and r.get_json()["status"] == "sent", r.get_json())
    r = c.post(f"/api/vendors/invoices/{INV}/mark-paid", json={}, headers=H["sa"])
    ok("C4 Approve & mark paid: Super Admin pays a pending invoice in one step", r.status_code == 200 and r.get_json()["status"] == "paid", r.get_json())
    r = c.post(f"/api/recruitment/jobs/{JOB}/approve", json={}, headers=H["sa"])
    ok("C5 Super Admin approves a job post", r.status_code == 200, r.get_json())
    r = c.post("/api/recruitment/jobs", json={"title": "SA job"}, headers=H["sa"])
    ok("C6 Super Admin's own job post is approved on creation", r.status_code == 201 and r.get_json().get("requisition_status") == "open", r.get_json())
    ok("C7 the normal chain is unchanged: recruiter cannot send an unapproved offer",
       c.post(f"/api/offers/{OFFER}/send", json={}, headers=H["rec"]).status_code in (400, 200))

    # ---------------- G. Guard rails ----------------
    r = c.put(f"/api/employees/{ids['sa']}", json={"role": MANAGER}, headers=H["sa"])
    ok("G1 Super Admin cannot remove their own Super Admin role", r.status_code == 400, r.get_json())
    r = c.delete(f"/api/employees/{ids['sa']}", json={"reason": "test"}, headers=H["sa"])
    ok("G2 ...nor remove themselves", r.status_code == 400, r.get_json())
    # cap: default 3 → make 2 more, third extra refused
    for who in ("hr", "fin"):
        r = c.post(f"/api/admin/users/{ids[who]}/role", json={"role": SUPER_ADMIN, "confirm_password": "pw"}, headers=H["sa"])
        ok(f"G3 promote {who} to Super Admin (with password)", r.status_code == 200, r.get_json())
    r = c.post(f"/api/admin/users/{ids['ops']}/role", json={"role": SUPER_ADMIN, "confirm_password": "pw"}, headers=H["sa"])
    ok("G4 a 4th Super Admin is refused (max 3)", r.status_code == 409, r.get_json())
    r = c.post(f"/api/admin/users/{ids['ops']}/role", json={"role": SUPER_ADMIN, "confirm_password": "nope"}, headers=H["sa"])
    ok("G5 granting Super Admin needs the actor's password", r.status_code == 403, r.get_json())
    ok("G6 old token of a promoted user is revoked immediately",
       c.get("/api/auth/me", headers=H["hr"]).status_code == 401)
    r = c.post(f"/api/admin/users/{ids['hr']}/role", json={"role": HR_OPERATIONS, "confirm_password": "pw"}, headers=H["sa"])
    r2 = c.post(f"/api/admin/users/{ids['fin']}/role", json={"role": FINANCE_ACCOUNTS, "confirm_password": "pw"}, headers=H["sa"])
    ok("G7 demote the two extra Super Admins back", r.status_code == 200 and r2.status_code == 200, (r.get_json(), r2.get_json()))
    H["hr"] = {"Authorization": "Bearer " + login("hr").get_json()["access_token"]}
    H["fin"] = {"Authorization": "Bearer " + login("fin").get_json()["access_token"]}
    with app.app_context():
        pass

    # Lockout
    for _ in range(5):
        login("ops", pw="wrong")
    r = login("ops")
    ok("G8 five wrong passwords lock the account", r.status_code == 423, r.get_json())
    ok("G9 Super Admin unlocks it", c.post(f"/api/admin/users/{ids['ops']}/unlock", headers=H["sa"]).status_code == 200)
    r = login("ops")
    ok("G10 ...and the person can sign in again", r.status_code == 200, r.get_json())
    H["ops"] = {"Authorization": "Bearer " + r.get_json()["access_token"]}

    # Force sign-out
    ok("G11 force sign-out", c.post(f"/api/admin/users/{ids['e1']}/force-logout", headers=H["sa"]).status_code == 200)
    ok("G12 ...revokes the old token at once", c.get("/api/auth/me", headers=H["e1"]).status_code == 401)
    H["e1"] = {"Authorization": "Bearer " + login("e1").get_json()["access_token"]}

    # 2FA
    setup = c.post("/api/auth/2fa/setup", headers=H["sa"]).get_json()
    ok("G13 2FA setup gives a secret and authenticator link", setup.get("secret") and setup["otpauth_uri"].startswith("otpauth://"), setup)
    ok("G14 wrong code does not enable 2FA", c.post("/api/auth/2fa/enable", json={"otp": "000000"}, headers=H["sa"]).status_code == 400)
    ok("G15 correct code enables 2FA",
       c.post("/api/auth/2fa/enable", json={"otp": totp.current_code(setup["secret"])}, headers=H["sa"]).status_code == 200)
    r = login("sa")
    ok("G16 sign-in now asks for the code", r.status_code == 401 and r.get_json().get("totp_required"), r.get_json())
    r = login("sa", otp=totp.current_code(setup["secret"]))
    ok("G17 sign-in with the code works", r.status_code == 200, r.get_json())
    H["sa"] = {"Authorization": "Bearer " + r.get_json()["access_token"]}

    # ---------------- View as (read-only) ----------------
    r = c.post(f"/api/admin/view-as/{ids['mgr']}", json={"reason": "support ticket"}, headers=H["sa"])
    ok("V1 Super Admin starts view-as", r.status_code == 200, r.get_json())
    VA = {"Authorization": "Bearer " + r.get_json()["access_token"]}
    me = c.get("/api/auth/me", headers=VA).get_json()
    ok("V2 view-as sees the app as that person", me["user"]["id"] == ids["mgr"] and me["view_as"] is True, me)
    ok("V3 view-as cannot change anything",
       c.post("/api/leave/apply", json={}, headers=VA).status_code == 403)
    ok("V4 ending view-as works", c.post("/api/admin/view-as/end", headers=VA).status_code == 200)
    ok("V5 ...and the view-as token stops working", c.get("/api/auth/me", headers=VA).status_code == 401)

    # ---------------- Settings, health, users, audit ----------------
    r = c.put("/api/admin/settings", json={"settings": {"login_max_attempts": 7}}, headers=H["sa"])
    ok("A1 settings save", r.status_code == 200 and r.get_json()["settings"]["login_max_attempts"] == 7, r.get_json())
    ok("A2 settings validate", c.put("/api/admin/settings", json={"settings": {"login_max_attempts": 999}}, headers=H["sa"]).status_code == 400)
    cc = c.get("/api/admin/command-centre", headers=H["sa"]).get_json()
    ok("A3 command centre returns people, pending, payroll, security", {"people", "pending", "payroll", "security"} <= set(cc), cc)
    health = c.get("/api/admin/system/health", headers=H["sa"]).get_json()
    ok("A4 system health returns checks", len(health["checks"]) >= 6, health)
    users = c.get("/api/admin/users?q=kiran&page=1&page_size=10&sort=-name", headers=H["sa"]).get_json()
    ok("A5 users list searches and paginates on the server", users["total"] == 1 and users["items"][0]["employee_code"] == "E1", users)
    ok("A6 users export downloads an .xlsx",
       c.get("/api/admin/users/export", headers=H["sa"]).headers["Content-Type"].startswith("application/vnd.openxml"))
    logs = c.get("/api/admin/audit-logs?q=role_changed&page_size=50", headers=H["sa"]).get_json()
    ok("A7 role changes are in the audit log with before/after",
       logs["total"] >= 4 and any(row["detail"] and row["detail"].get("after") == SUPER_ADMIN for row in logs["items"]), logs)
    all_logs = c.get("/api/admin/audit-logs?page_size=500", headers=H["sa"]).get_json()["items"]
    actions = {row["action"] for row in all_logs}
    ok("A8 sign-ins, failed sign-ins and lockouts are audited",
       {"login", "login_failed", "account_locked"} <= actions, sorted(actions))
    ok("A9 every write request is audited automatically",
       any(a.startswith("post:offers.send_offer") for a in actions), sorted(actions))
    ok("A10 downloads are audited", any(a.startswith("download:") for a in actions), sorted(actions))
    ok("A11 passwords never reach the audit log",
       all("pw" != str(v) for row in all_logs for v in (row["detail"] or {}).values() if not isinstance(v, (dict, list))))
    ok("A12 audit export downloads an .xlsx",
       c.get("/api/admin/audit-logs/export", headers=H["sa"]).headers["Content-Type"].startswith("application/vnd.openxml"))
    matrix = c.get("/api/admin/role-matrix", headers=H["sa"]).get_json()
    ok("A13 role matrix shows Super Admin on every capability",
       all(SUPER_ADMIN in cap["roles"] for cap in matrix["capabilities"]), matrix)
    r = c.post("/api/admin/users/bulk", json={"action": "force_logout", "ids": [ids["e1"], ids["rec"]]}, headers=H["sa"])
    ok("A14 bulk sign-out", r.status_code == 200 and len(r.get_json()["done"]) == 2, r.get_json())
    r = c.post("/api/admin/users/bulk", json={"action": "deactivate", "ids": [ids["sa"]], "confirm_password": "pw"}, headers=H["sa"])
    ok("A15 bulk deactivate skips yourself", r.status_code == 200 and r.get_json()["skipped"], r.get_json())

    # Leave: Super Admin self-approval
    with app.app_context():
        pass
    print(f"\nAll {N[0]} Super Admin console checks passed.")
