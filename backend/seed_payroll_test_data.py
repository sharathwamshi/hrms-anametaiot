"""Seed repeatable, test-only November 2026 payroll records.

Run from backend/ with:
    python seed_payroll_test_data.py --apply
"""

import argparse
import calendar
from datetime import date, timedelta
from decimal import Decimal
import os
import random
import secrets

from sqlalchemy import or_

from app import create_app
from app.extensions import db
from app.models import (
    Attendance,
    CompanyPayslipTemplate,
    Department,
    Holiday,
    Payslip,
    SalaryStructure,
    SalaryTemplate,
    User,
)
from app.roles import EMPLOYEE, FINANCE_ACCOUNTS
from app.routes.payroll import (
    _apply_payslip_payload,
    _attendance_for_period,
    _generate_record_pdf,
    _payslip_snapshot,
    _preview_payload_for_user,
    _record_payroll_audit,
    _record_revision,
    _remove_private_pdf,
)


YEAR = 2026
MONTH = 11
LOCAL_DB_NAME = "anametaiot_hrms"
LOCAL_DB_HOSTS = {"localhost", "127.0.0.1", "::1"}
EMPLOYEE_CODE_PREFIX = "TESTPAY26-"
TEMPLATE_NAME_PREFIX = "TESTPAY26 Standard"
# Existing payslip totals use MySQL FLOAT columns and are returned at limited precision.
FLOAT_MONEY_TOLERANCE = Decimal("0.5")
TEMPLATE_VALUES = {
    "basic_pct": 50,
    "hra_pct": 25,
    "special_allowance_pct": 15,
    "other_allowance_pct": 10,
    "transport_flat": 0,
    "pf_employee_pct": 0,
    "esi_employee_pct": 0,
    "insurance_pct": 0,
    "professional_tax_flat": 200,
    "tds_pct": 0,
    "employee_pf_rate_pct": 12,
    "employer_pf_rate_pct": 0,
    "employer_pf_flat": 0,
    "tds_flat": 0,
    "insurance_months": [],
    "insurance_amounts": {},
}

EMPLOYEES = (
    ("AF", "Acknowledger First Pvt Ltd", "01", "Software Engineer", "3.2", "0.5"),
    ("AF", "Acknowledger First Pvt Ltd", "02", "QA Engineer", "4.5", "1.0"),
    ("AF", "Acknowledger First Pvt Ltd", "03", "Data Analyst", "5.8", "1.5"),
    ("AF", "Acknowledger First Pvt Ltd", "04", "UI/UX Designer", "7.2", "2.0"),
    ("AF", "Acknowledger First Pvt Ltd", "05", "Senior Engineer", "9.5", "2.5"),
    ("AM", "Ana Meta IoT", "01", "Software Engineer", "3.7", "3.0"),
    ("AM", "Ana Meta IoT", "02", "QA Engineer", "5.1", "3.5"),
    ("AM", "Ana Meta IoT", "03", "Data Analyst", "6.4", "4.0"),
    ("AM", "Ana Meta IoT", "04", "IoT Engineer", "8.1", "4.5"),
    ("AM", "Ana Meta IoT", "05", "Senior Engineer", "10.8", "5.0"),
    ("VK", "Vkalpa Innovations", "01", "Software Engineer", "4.0", "0.5"),
    ("VK", "Vkalpa Innovations", "02", "QA Engineer", "5.3", "1.5"),
    ("VK", "Vkalpa Innovations", "03", "Data Analyst", "6.9", "2.5"),
    ("VK", "Vkalpa Innovations", "04", "IoT Engineer", "8.8", "3.5"),
    ("VK", "Vkalpa Innovations", "05", "Senior Engineer", "12.4", "4.5"),
)


def _template_for_company(company_code, company_name, actor_id):
    name = f"{TEMPLATE_NAME_PREFIX} - {company_code}"
    matches = SalaryTemplate.query.filter_by(
        name=name,
        company_name=company_name,
    ).all()
    if len(matches) > 1:
        raise ValueError(f"Duplicate test salary templates found for {company_name}.")
    if matches:
        template = matches[0]
        for field, expected in TEMPLATE_VALUES.items():
            if getattr(template, field) != expected:
                raise ValueError(f"Existing test salary template has unexpected {field}: {name}.")
        return template

    template = SalaryTemplate(
        name=name,
        description="TESTPAY26 repeatable payroll test template",
        company_name=company_name,
        created_by=actor_id,
        **TEMPLATE_VALUES,
    )
    db.session.add(template)
    db.session.flush()
    return template


def _user_for_employee(employee, department):
    company_code, company_name, number, designation, _lpa, _lop = employee
    employee_code = f"{EMPLOYEE_CODE_PREFIX}{company_code}{number}"
    email = f"testpay26-{company_code.lower()}{number}@example.invalid"
    full_name = f"Payroll Test {company_code} {number}"
    matches = User.query.filter(
        or_(User.employee_code == employee_code, User.email == email)
    ).all()
    if len(matches) > 1:
        raise ValueError(f"Employee code or email collision for {employee_code}.")
    if matches:
        user = matches[0]
        if (
            user.employee_code != employee_code
            or user.email != email
            or user.full_name != full_name
            or user.company_name != company_name
            or user.role != EMPLOYEE
            or not user.is_active
        ):
            raise ValueError(f"Existing employee does not match test seed identity: {employee_code}.")
        return user

    user = User(
        employee_code=employee_code,
        full_name=full_name,
        email=email,
        role=EMPLOYEE,
        employee_category="full_time",
        company_name=company_name,
        designation=designation,
        department_id=department.id,
        date_of_joining=date(2026, 1, 5),
        is_active=True,
    )
    user.set_password(secrets.token_urlsafe(24))
    db.session.add(user)
    db.session.flush()
    return user


def _structure_for_user(user, template, lpa):
    annual_ctc = Decimal(lpa) * Decimal("100000")
    structure = SalaryStructure.query.filter_by(user_id=user.id).one_or_none()
    if structure:
        if (
            structure.annual_ctc is None
            or Decimal(str(structure.annual_ctc)) != annual_ctc
        ):
            raise ValueError(f"Existing salary structure does not match {user.employee_code}.")
        if (
            structure.salary_template
            and structure.salary_template.company_name != user.company_name
        ):
            raise ValueError(f"Existing salary template belongs to another company for {user.employee_code}.")
        return structure

    structure = SalaryStructure(
        user_id=user.id,
        salary_template_id=template.id,
        annual_ctc=annual_ctc,
        employee_overrides={},
    )
    db.session.add(structure)
    db.session.flush()
    return structure


def _attendance_statuses(workdays, employee_index, absent_count, half_day_count):
    shuffled_workdays = workdays[:]
    random.Random(202611 + employee_index).shuffle(shuffled_workdays)
    absent_dates = set(shuffled_workdays[:absent_count])
    half_day_dates = set(
        shuffled_workdays[absent_count:absent_count + half_day_count]
    )
    return {
        work_date: (
            "absent" if work_date in absent_dates
            else "half_day" if work_date in half_day_dates
            else "present"
        )
        for work_date in workdays
    }


def _validate_seeded_attendance(rows, expected_statuses, employee_code):
    actual_statuses = {row.work_date: row.status for row in rows}
    if actual_statuses != expected_statuses:
        raise ValueError(f"Attendance changed outside the test seed for {employee_code}.")
    for row in rows:
        expected_status = expected_statuses[row.work_date]
        expected_hours = 8 if expected_status == "present" else 3.5 if expected_status == "half_day" else 0
        expected_reason = "Payroll test data" if expected_status == "absent" else None
        expected_note = "TESTPAY26 seeded absence" if expected_status == "absent" else None
        if (
            row.clock_in is not None
            or row.clock_out is not None
            or row.total_hours != expected_hours
            or row.absence_reason != expected_reason
            or row.absence_note != expected_note
        ):
            raise ValueError(
                f"Attendance details changed outside the test seed for {employee_code}."
            )


def _attendance_for_user(user, employee_index, lop_text, holiday_dates):
    first = date(YEAR, MONTH, 1)
    days_in_month = calendar.monthrange(YEAR, MONTH)[1]
    workdays = [
        first + timedelta(days=offset)
        for offset in range(days_in_month)
        if (first + timedelta(days=offset)).weekday() != 6
        and (first + timedelta(days=offset)) not in holiday_dates
    ]
    lop = Decimal(lop_text)
    absent_count = min(5, int(lop))
    half_day_count = int((lop - Decimal(absent_count)) * 2)
    if (
        absent_count > 5
        or absent_count + half_day_count > len(workdays)
        or Decimal(absent_count) + Decimal(half_day_count) / 2 != lop
    ):
        raise ValueError(f"Invalid test attendance plan for {user.employee_code}.")
    expected_statuses = _attendance_statuses(
        workdays,
        employee_index,
        absent_count,
        half_day_count,
    )
    previous_lop = Decimal("1") + Decimal("0.5") * employee_index
    previous_absent_count = int(previous_lop)
    previous_half_day_count = int((previous_lop - previous_absent_count) * 2)
    previous_statuses = _attendance_statuses(
        workdays,
        employee_index,
        previous_absent_count,
        previous_half_day_count,
    )

    existing_rows = Attendance.query.filter(
        Attendance.user_id == user.id,
        Attendance.work_date >= first,
        Attendance.work_date <= date(YEAR, MONTH, days_in_month),
    ).all()
    existing_statuses = {row.work_date: row.status for row in existing_rows}
    was_previous_seed = False
    if existing_rows and existing_statuses == expected_statuses:
        _validate_seeded_attendance(existing_rows, expected_statuses, user.employee_code)
    elif existing_rows and existing_statuses == previous_statuses:
        _validate_seeded_attendance(existing_rows, previous_statuses, user.employee_code)
        was_previous_seed = True
        for row in existing_rows:
            status = expected_statuses[row.work_date]
            row.status = status
            row.total_hours = 8 if status == "present" else 3.5 if status == "half_day" else 0
            row.absence_reason = "Payroll test data" if status == "absent" else None
            row.absence_note = "TESTPAY26 seeded absence" if status == "absent" else None
    elif existing_rows:
        raise ValueError(
            f"Attendance changed outside the test seed for {user.employee_code}; "
            "nothing was overwritten."
        )
    if not existing_rows:
        for work_date, status in expected_statuses.items():
            db.session.add(Attendance(
                user_id=user.id,
                work_date=work_date,
                status=status,
                total_hours=8 if status == "present" else 3.5 if status == "half_day" else 0,
                absence_reason="Payroll test data" if status == "absent" else None,
                absence_note="TESTPAY26 seeded absence" if status == "absent" else None,
            ))
        db.session.flush()

    attendance = _attendance_for_period(user.id, MONTH, YEAR)
    if Decimal(str(attendance["lop_days"])) != lop:
        raise ValueError(
            f"Attendance-derived LOP mismatch for {user.employee_code}: "
            f"expected {lop}, got {attendance['lop_days']}."
        )
    return expected_statuses, attendance, was_previous_seed


def _assert_local_database():
    url = db.engine.url
    if url.database != LOCAL_DB_NAME or url.host not in LOCAL_DB_HOSTS:
        raise RuntimeError(
            "This test-data seed is restricted to the local anametaiot_hrms database."
        )


def _assert_close(actual, expected, label, tolerance=Decimal("0.01")):
    if abs(Decimal(str(actual)) - Decimal(str(expected))) > tolerance:
        raise ValueError(f"{label} mismatch: expected {expected}, got {actual}.")


def _validate_components(actual, expected, label):
    if len(actual or []) != len(expected or []):
        raise ValueError(f"{label} component count does not match the payroll preview.")
    for saved, calculated in zip(actual or [], expected or []):
        if saved.get("name") != calculated.get("name"):
            raise ValueError(f"{label} component names do not match the payroll preview.")
        _assert_close(
            saved.get("amount"),
            calculated.get("amount"),
            f"{label} {saved.get('name')}",
        )


def _validate_payslip(payslip, preview, employee_code, annual_ctc):
    for field in (
        "days_present",
        "days_on_leave",
        "lop_days",
        "gross_earnings",
        "total_deductions",
        "net_pay",
        "total_working_days",
        "total_paid_days",
    ):
        tolerance = (
            FLOAT_MONEY_TOLERANCE
            if field in {"gross_earnings", "total_deductions", "net_pay"}
            else Decimal("0.01")
        )
        _assert_close(
            getattr(payslip, field),
            preview[field],
            f"{employee_code} {field}",
            tolerance=tolerance,
        )
    if payslip.gross_earnings <= 0 or payslip.total_deductions > payslip.gross_earnings:
        raise ValueError(f"Invalid gross or deductions for {employee_code}.")
    _assert_close(
        payslip.net_pay,
        payslip.gross_earnings - payslip.total_deductions,
        f"{employee_code} net pay",
        tolerance=FLOAT_MONEY_TOLERANCE,
    )
    _assert_close(
        payslip.gross_earnings,
        Decimal(str(annual_ctc)) / Decimal(12),
        f"{employee_code} monthly gross",
        tolerance=FLOAT_MONEY_TOLERANCE,
    )
    _validate_components(payslip.earnings, preview["earnings"], f"{employee_code} earnings")
    _validate_components(payslip.deductions, preview["deductions"], f"{employee_code} deductions")
    deductions = {row["name"]: Decimal(str(row["amount"])) for row in payslip.deductions}
    expected_pf = next(
        (row["amount"] for row in preview["deductions"] if row["name"] == "Employee PF"),
        0,
    )
    _assert_close(
        deductions.get("Employee PF", 0),
        expected_pf,
        f"{employee_code} employee PF",
    )
    _assert_close(
        deductions.get("Absent", 0),
        Decimal(str(preview["gross_earnings"]))
        * Decimal(str(payslip.lop_days))
        / Decimal(str(calendar.monthrange(YEAR, MONTH)[1])),
        f"{employee_code} LOP deduction",
    )
    if payslip.net_pay < 0:
        raise ValueError(f"Net pay cannot be negative for {employee_code}.")


def _seed(app):
    generated_pdf_keys = []
    replaced_pdf_keys = []
    with app.app_context():
        _assert_local_database()
        actor = User.query.filter_by(
            role=FINANCE_ACCOUNTS,
            is_active=True,
        ).order_by(User.id.asc()).first()
        if actor is None:
            raise ValueError("An active Finance & Accounts user is required for payroll audit records.")
        actor_id = actor.id
        department = Department.query.filter_by(name="Engineering").one_or_none()
        if department is None:
            raise ValueError("The existing Engineering department is required for the test employees.")
        department_id = department.id
        layouts = {
            row[0] for row in db.session.query(CompanyPayslipTemplate.company_name).all()
        }
        missing_layouts = sorted({employee[1] for employee in EMPLOYEES} - layouts)
        if missing_layouts:
            raise ValueError(f"Missing company payslip layouts: {', '.join(missing_layouts)}.")
        db.session.rollback()

        try:
            with db.session.begin():
                holiday_dates = {
                    row[0] for row in db.session.query(Holiday.holiday_date).filter(
                        Holiday.holiday_date >= date(YEAR, MONTH, 1),
                        Holiday.holiday_date <= date(YEAR, MONTH, 30),
                    ).all()
                }
                templates = {}
                for company_code, company_name, *_rest in EMPLOYEES:
                    if company_name not in templates:
                        templates[company_name] = _template_for_company(
                            company_code, company_name, actor_id,
                        )

                department = db.session.get(Department, department_id)
                users = []
                statuses_by_user = {}
                attendance_by_user = {}
                previous_seed_by_user = {}
                for employee_index, employee in enumerate(EMPLOYEES):
                    _company_code, company_name, _number, _designation, lpa, lop = employee
                    user = _user_for_employee(employee, department)
                    _structure_for_user(user, templates[company_name], lpa)
                    statuses, attendance, was_previous_seed = _attendance_for_user(
                        user, employee_index, lop, holiday_dates,
                    )
                    users.append(user)
                    statuses_by_user[user.id] = statuses
                    attendance_by_user[user.id] = attendance
                    previous_seed_by_user[user.id] = was_previous_seed

                db.session.flush()
                for user in users:
                    preview = _preview_payload_for_user(user, MONTH, YEAR)
                    payslip = Payslip.query.filter_by(
                        user_id=user.id,
                        month=MONTH,
                        year=YEAR,
                    ).one_or_none()
                    if payslip is None:
                        payslip = Payslip(
                            user_id=user.id,
                            generated_by=actor_id,
                            status="draft",
                            template_snapshot=preview["template_snapshot"],
                        )
                        _apply_payslip_payload(payslip, preview, user)
                        db.session.add(payslip)
                        db.session.flush()
                        _generate_record_pdf(payslip)
                        generated_pdf_keys.append(payslip.pdf_path)
                        _record_revision(payslip, actor_id, "created")
                        _record_payroll_audit(
                            user.id,
                            actor_id,
                            "payslip_created",
                            new=_payslip_snapshot(payslip),
                            payslip_id=payslip.id,
                        )
                    elif previous_seed_by_user[user.id]:
                        if payslip.status != "draft" or payslip.pdf_is_uploaded:
                            raise ValueError(
                                f"Refusing to overwrite a published or uploaded payslip for {user.employee_code}."
                            )
                        if payslip.pdf_path and not payslip.pdf_path.startswith(f"{YEAR}/{MONTH:02d}/"):
                            raise ValueError(
                                f"Unexpected PDF path for {user.employee_code}; refusing to replace it."
                            )
                        previous_snapshot = _payslip_snapshot(payslip)
                        previous_pdf_key = payslip.pdf_path
                        _apply_payslip_payload(payslip, preview, user)
                        _generate_record_pdf(payslip)
                        generated_pdf_keys.append(payslip.pdf_path)
                        if previous_pdf_key:
                            replaced_pdf_keys.append(previous_pdf_key)
                        _record_revision(payslip, actor_id, "updated")
                        _record_payroll_audit(
                            user.id,
                            actor_id,
                            "payslip_updated",
                            previous=previous_snapshot,
                            new=_payslip_snapshot(payslip),
                            payslip_id=payslip.id,
                        )
                    _validate_payslip(
                        payslip,
                        preview,
                        user.employee_code,
                        user.salary_structure.annual_ctc,
                    )
                    pdf_path = os.path.join(
                        app.config["PAYSLIP_FOLDER"],
                        *str(payslip.pdf_path or "").split("/"),
                    )
                    if not payslip.pdf_path or not os.path.isfile(pdf_path):
                        if payslip.pdf_is_uploaded:
                            raise ValueError(
                                f"Uploaded payslip PDF is missing for {user.employee_code}; "
                                "the seed will not replace uploaded files."
                            )
                        _generate_record_pdf(payslip)
                        generated_pdf_keys.append(payslip.pdf_path)
                    pdf_path = os.path.join(
                        app.config["PAYSLIP_FOLDER"],
                        *str(payslip.pdf_path or "").split("/"),
                    )
                    if not payslip.pdf_path or not os.path.isfile(pdf_path):
                        raise ValueError(f"Payslip PDF was not saved for {user.employee_code}.")
                db.session.flush()
                summary_rows = _verified_summary(
                    users,
                    statuses_by_user,
                    attendance_by_user,
                )
        except Exception:
            db.session.rollback()
            for key in generated_pdf_keys:
                _remove_private_pdf(key)
            raise

        for key in replaced_pdf_keys:
            _remove_private_pdf(key)
        _print_summary(summary_rows)


def _verified_summary(users, statuses_by_user, attendance_by_user):
    if len(users) != 15:
        raise ValueError(f"Expected 15 seeded employees, found {len(users)}.")
    if len({Decimal(str(user.salary_structure.annual_ctc)) for user in users}) != 15:
        raise ValueError("All 15 seeded employees must have different annual CTC values.")
    if any(attendance_by_user[user.id]["lop_days"] <= 0 for user in users):
        raise ValueError("Every seeded employee must have positive LOP.")
    if any(attendance_by_user[user.id]["lop_days"] > 5 for user in users):
        raise ValueError("Test LOP days must not exceed five.")
    if len({attendance_by_user[user.id]["lop_days"] for user in users}) < 2:
        raise ValueError("Test LOP values must vary across employees.")

    counts = {}
    for company_code, company_name, *_rest in EMPLOYEES:
        count = User.query.filter(
            User.employee_code.like(f"{EMPLOYEE_CODE_PREFIX}{company_code}%"),
            User.company_name == company_name,
            User.is_active.is_(True),
        ).count()
        counts[company_name] = count
    if any(count != 5 for count in counts.values()):
        raise ValueError(f"Expected five test employees per company; got {counts}.")
    marked_users = User.query.filter(
        User.employee_code.like(f"{EMPLOYEE_CODE_PREFIX}%")
    ).all()
    if {user.employee_code for user in marked_users} != {
        f"{EMPLOYEE_CODE_PREFIX}{company_code}{number}"
        for company_code, _company, number, *_rest in EMPLOYEES
    }:
        raise ValueError("Unexpected employee codes found under the TESTPAY26 marker.")

    slips = Payslip.query.filter(
        Payslip.user_id.in_([user.id for user in users]),
        Payslip.month == MONTH,
        Payslip.year == YEAR,
    ).all()
    if len(slips) != 15:
        raise ValueError(f"Expected 15 November payslips, found {len(slips)}.")
    if len({round(slip.gross_earnings, 2) for slip in slips}) != 15:
        raise ValueError("Different CTC values did not produce different gross earnings.")

    summary_rows = []
    for employee, user in zip(EMPLOYEES, users):
        _company_code, company_name, _number, _designation, lpa, _lop = employee
        statuses = statuses_by_user[user.id]
        if sum(status == "absent" for status in statuses.values()) > 5:
            raise ValueError(f"{user.employee_code} has more than five absent days.")
        summary_rows.append((
            company_name,
            user.full_name,
            user.employee_code,
            lpa,
            sum(status == "present" for status in statuses.values()),
            sum(status == "half_day" for status in statuses.values()),
            sum(status == "absent" for status in statuses.values()),
            attendance_by_user[user.id]["lop_days"],
        ))
    return summary_rows


def _print_summary(summary_rows):
    print(
        f"Verified: 15 active employees, 15 distinct CTCs, absent days from 0 to 5, "
        f"positive LOP up to 5, and 15 November {YEAR} payslips."
    )
    print(
        "| Company | Employee Name | Employee ID | Annual CTC (LPA) | "
        "Present Days | Half-days | Absent Days | LOP Days |"
    )
    print("|---|---|---|---:|---:|---:|---:|---:|")
    for (
        company_name,
        full_name,
        employee_code,
        lpa,
        present_count,
        half_day_count,
        absent_count,
        lop_days,
    ) in summary_rows:
        print(
            f"| {company_name} | {full_name} | {employee_code} | {lpa} | "
            f"{present_count} | {half_day_count} | {absent_count} | "
            f"{lop_days:g} |"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write the test-only users, attendance, salary structures, templates, and payslips",
    )
    args = parser.parse_args()
    if not args.apply:
        parser.error("No changes made. Pass --apply to seed the confirmed local test database.")

    _seed(create_app())


if __name__ == "__main__":
    main()
