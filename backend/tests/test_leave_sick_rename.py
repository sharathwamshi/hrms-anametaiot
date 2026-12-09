"""Two leave types: Sick Leave (the former Paid Leave) and Casual Leave.
Run from backend/:  python tests/test_leave_sick_rename.py"""
import sys
import tempfile
from datetime import date

sys.path.insert(0, ".")
from config import Config


class TestConfig(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    TESTING = True
    SELFIE_FOLDER = tempfile.mkdtemp(prefix="selfies_sick_")


from app import create_app
from app.extensions import db
from app.models import Department, LeaveBalance, LeaveRequest, LeaveType, User
from app.roles import EMPLOYEE, MANAGER, SUPER_ADMIN
from app.utils.company_time import company_today

app = create_app(TestConfig)
N = [0]


def ok(label, cond, extra=""):
    N[0] += 1
    print(f"[{'PASS' if cond else 'FAIL'}] {label} {'' if cond else extra}")
    if not cond:
        raise SystemExit(f"STOPPED at: {label}")


def next_weekday(after, weekday, weeks=0):
    from datetime import timedelta
    day = after + timedelta(days=1)
    while day.weekday() != weekday:
        day += timedelta(days=1)
    return day + timedelta(days=7 * weeks)


with app.app_context():
    db.create_all()
    dept = Department(name="Eng")
    db.session.add(dept)
    db.session.flush()

    def mk(code, role, manager_id=None, joined=date(2024, 1, 1)):
        user = User(employee_code=code, full_name=f"User {code}", email=f"{code.lower()}@t.com", role=role,
                    department_id=dept.id, manager_id=manager_id, date_of_joining=joined, company_name="Ana Meta IoT")
        user.set_password("pw")
        db.session.add(user)
        db.session.flush()
        return user

    sa = mk("SA1", SUPER_ADMIN)
    mgr = mk("M1", MANAGER)
    emp = mk("E1", EMPLOYEE, mgr.id)
    emp2 = mk("E2", EMPLOYEE, mgr.id)
    newbie = mk("N1", EMPLOYEE, mgr.id, joined=company_today())
    sick = LeaveType(name="Sick Leave", annual_quota=6, category="sick")
    casual = LeaveType(name="Casual Leave", annual_quota=0, category="casual")
    db.session.add_all([sick, casual])
    db.session.commit()
    SICK, CASUAL, EMP, EMP2 = sick.id, casual.id, emp.id, emp2.id

    ok("T1 a type created without a category gets one from its name",
       LeaveType(name="Casual Leave X").category == "casual" and LeaveType(name="Annual").category == "sick")

    c = app.test_client()

    def login(code):
        return {"Authorization": "Bearer " + c.post("/api/auth/login", json={"email": f"{code.lower()}@t.com", "password": "pw"}).get_json()["access_token"]}

    H = {code: login(code) for code in ("SA1", "M1", "E1", "E2", "N1")}

    types = c.get("/api/leave/types", headers=H["E1"]).get_json()
    ok("T2 the API lists exactly Sick Leave and Casual Leave with their category",
       sorted((t["name"], t["category"]) for t in types) == [("Casual Leave", "casual"), ("Sick Leave", "sick")], types)

    today = company_today()
    year = today.year
    mon = next_weekday(today, 0)
    tue = next_weekday(today, 1)
    if tue < mon:
        tue = next_weekday(mon, 1)
    wed = next_weekday(mon, 2)

    bal = c.get(f"/api/leave/balances?year={mon.year}", headers=H["E1"]).get_json()
    sick_row = next(b for b in bal if b["leave_category"] == "sick")
    ok("T3 Sick Leave has the 6-day balance and eligibility info", sick_row["allocated"] == 6 and sick_row["eligibility_status"] == "eligible", bal)

    r = c.post("/api/leave/apply", json={"leave_type_id": SICK, "start_date": mon.isoformat(), "end_date": tue.isoformat(), "reason": "fever"}, headers=H["N1"])
    ok("T4 Sick Leave is blocked in the first three months", r.status_code == 400 and "Sick Leave is unavailable" in r.get_json()["message"], r.get_json())

    r = c.post("/api/leave/apply", json={"leave_type_id": SICK, "start_date": mon.isoformat(), "end_date": tue.isoformat(), "reason": "fever"}, headers=H["E1"])
    ok("T5 an eligible employee applies for Sick Leave", r.status_code == 201, r.get_json())
    sick_req = r.get_json()["id"]

    r = c.post(f"/api/leave/{sick_req}/decision", json={"decision": "approved"}, headers=H["M1"])
    ok("T6 the manager approves Sick Leave in one step (no Paid/Casual choice)",
       r.status_code == 200 and r.get_json()["status"] == "approved" and r.get_json()["final_classification"] is None, r.get_json())
    used = LeaveBalance.query.filter_by(user_id=EMP, leave_type_id=SICK, year=mon.year).first().used
    ok("T7 approval uses the Sick Leave balance", used == 2, used)

    big_end = next_weekday(wed, 2, weeks=1)
    r = c.post("/api/leave/apply", json={"leave_type_id": SICK, "start_date": wed.isoformat(), "end_date": big_end.isoformat(), "reason": "long"}, headers=H["E1"])
    ok("T8 asking for more Sick days than remain is refused", r.status_code == 409, r.get_json())

    r = c.post("/api/leave/apply", json={"leave_type_id": CASUAL, "start_date": mon.isoformat(), "end_date": tue.isoformat(), "reason": "personal"}, headers=H["E2"])
    ok("T9 Casual Leave has no limit", r.status_code == 201, r.get_json())
    casual_req = r.get_json()["id"]
    r = c.post(f"/api/leave/{casual_req}/decision", json={"decision": "rejected", "comment": "busy"}, headers=H["M1"])
    r = c.post(f"/api/leave/{casual_req}/reapprove", json={}, headers=H["M1"])
    ok("T10 a rejected Casual Leave can be re-approved (no balance needed)", r.status_code == 200 and r.get_json()["status"] == "approved", r.get_json())

    from app.routes.payroll import _attendance_for_period
    p_sick = _attendance_for_period(EMP, mon.month, mon.year)
    p_casual = _attendance_for_period(EMP2, mon.month, mon.year)
    ok("T11 payroll: Sick days are paid leave, not loss of pay", p_sick["leave_days"] >= 1, p_sick)
    ok("T12 payroll: Casual days are loss of pay", p_casual["leave_days"] == 0 and p_casual["lop_days"] >= p_sick["lop_days"] + 1, (p_sick, p_casual))

    r = c.post(f"/api/leave/{sick_req}/cancel", json={}, headers=H["E1"])
    used = LeaveBalance.query.filter_by(user_id=EMP, leave_type_id=SICK, year=mon.year).first().used
    ok("T13 cancelling approved Sick Leave gives the days back", r.status_code == 200 and used == 0, (r.get_json(), used))

    req = LeaveRequest.query.get(casual_req)
    ok("T14 leave requests carry their category", req.to_dict()["leave_category"] == "casual")

    print(f"\nAll {N[0]} Sick/Casual leave checks passed.")
