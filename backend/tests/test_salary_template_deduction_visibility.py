import io
import zipfile
from unittest.mock import patch

import pdfplumber

from app import create_app
from app.extensions import db
from app.models import SalaryStructure, User
from app.roles import EMPLOYEE, FINANCE_ACCOUNTS
from config import Config


def _pdf_text(content):
    with pdfplumber.open(io.BytesIO(content)) as document:
        return " ".join((document.pages[0].extract_text() or "").split())


def test_template_deduction_visibility_is_saved_and_only_changes_payslip_display(tmp_path):
    class TestConfig(Config):
        SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
        SQLALCHEMY_TRACK_MODIFICATIONS = False
        TESTING = True
        JWT_SECRET_KEY = "test-jwt-secret-key-for-deduction-visibility"
        PAYSLIP_FOLDER = str(tmp_path)

    app = create_app(TestConfig)
    company_name = "Acknowledger First Pvt Ltd"
    preference_sets = [
        ("All Deductions", None),
        ("No Deductions", {
            "employee_pf": False,
            "insurance": False,
            "professional_tax": False,
            "tds": False,
            "employer_pf": False,
            "absent": False,
        }),
        ("Partial Deductions", {
            "employee_pf": True,
            "insurance": False,
            "professional_tax": True,
            "tds": False,
            "employer_pf": False,
            "absent": True,
        }),
    ]

    with app.app_context():
        db.create_all()
        try:
            finance = User(
                employee_code="FIN-VIS",
                full_name="Finance Visibility",
                email="finance-visibility@test.com",
                role=FINANCE_ACCOUNTS,
                company_name=company_name,
            )
            finance.set_password("test-password")
            employees = [
                User(
                    employee_code=f"EMP-VIS-{index}",
                    full_name=f"Visibility Employee {index}",
                    email=f"visibility-{index}@test.com",
                    role=EMPLOYEE,
                    company_name=company_name,
                    employee_category="full_time",
                )
                for index in range(1, 4)
            ]
            for employee in employees:
                employee.set_password("test-password")
            db.session.add_all([finance, *employees])
            db.session.commit()

            client = app.test_client()
            login = client.post(
                "/api/auth/login",
                json={"email": finance.email, "password": "test-password"},
            )
            assert login.status_code == 200
            headers = {"Authorization": f"Bearer {login.get_json()['access_token']}"}

            template_ids = []
            for (name, visibility), employee in zip(preference_sets, employees):
                payload = {
                    "name": name,
                    "company_name": company_name,
                    "basic_pct": 100,
                    "hra_pct": 0,
                    "special_allowance_pct": 0,
                    "other_allowance_pct": 0,
                    "employee_pf_rate_pct": 10,
                    "employer_pf_rate_pct": 5,
                    "professional_tax_flat": 200,
                    "tds_flat": 300,
                    "insurance_months": [1],
                    "insurance_amounts": {"1": 100},
                    "earnings_confirmed": True,
                    "deductions_confirmed": True,
                }
                if visibility is not None:
                    payload["deduction_visibility"] = visibility
                response = client.post("/api/payroll/templates", headers=headers, json=payload)
                assert response.status_code == 201
                template = response.get_json()
                template_ids.append(template["id"])
                db.session.add(SalaryStructure(
                    user_id=employee.id,
                    annual_ctc=120000,
                ))
            db.session.commit()

            updated_template = client.put(
                f"/api/payroll/templates/{template_ids[2]}",
                headers=headers,
                json={
                    "name": preference_sets[2][0],
                    "company_name": company_name,
                    "deduction_visibility": preference_sets[2][1],
                    "earnings_confirmed": True,
                    "deductions_confirmed": True,
                },
            )
            assert updated_template.status_code == 200
            for template_id, employee in zip(template_ids, employees):
                assignment = client.post(
                    f"/api/payroll/templates/{template_id}/assign",
                    headers=headers,
                    json={"employee_ids": [employee.id]},
                )
                assert assignment.status_code == 200

            templates_response = client.get("/api/payroll/templates", headers=headers)
            assert templates_response.status_code == 200
            templates_by_id = {item["id"]: item for item in templates_response.get_json()}
            assert templates_by_id[template_ids[0]]["deduction_visibility"] == {
                "employee_pf": True,
                "insurance": True,
                "professional_tax": True,
                "tds": True,
                "employer_pf": True,
                "absent": True,
            }
            assert templates_by_id[template_ids[1]]["deduction_visibility"] == preference_sets[1][1]
            assert templates_by_id[template_ids[2]]["deduction_visibility"] == preference_sets[2][1]

            attendance = {
                "days_in_month": 31,
                "working_days": 22,
                "present_days": 22,
                "leave_days": 0,
                "lop_days": 0,
                "paid_days": 31,
            }
            with patch("app.routes.payroll._attendance_for_period", return_value=attendance):
                generated = client.post(
                    "/api/payroll/generate-selected",
                    headers=headers,
                    json={
                        "company_name": company_name,
                        "employee_category": "full_time",
                        "user_ids": [employee.id for employee in employees],
                        "month": 1,
                        "year": 2027,
                    },
                )
            assert generated.status_code == 201
            payslips = generated.get_json()
            by_user = {payslip["user_id"]: payslip for payslip in payslips}
            assert len(by_user) == 3

            expected_names = {
                employees[0].id: {
                    "Employee PF", "Insurance", "Professional Tax", "TDS", "Employer PF", "Absent",
                },
                employees[1].id: set(),
                employees[2].id: {"Employee PF", "Professional Tax", "Absent"},
            }
            hidden_names = {
                "Employee PF", "Insurance", "Professional Tax", "TDS", "Employer PF", "Absent",
            }
            for employee in employees:
                payslip = by_user[employee.id]
                assert payslip["gross_earnings"] == 10000
                assert payslip["total_deductions"] == 2100
                assert payslip["net_pay"] == 7900
                assert len(payslip["deductions"]) == 6
                pdf_response = client.get(
                    f"/api/payroll/payslips/{payslip['id']}/pdf",
                    headers=headers,
                )
                assert pdf_response.status_code == 200
                text = _pdf_text(pdf_response.data)
                for name in expected_names[employee.id]:
                    assert name in text
                for name in hidden_names - expected_names[employee.id]:
                    assert name not in text
                assert "2,100.00" in text
                assert "7,900.00" in text

            partial_payslip = by_user[employees[2].id]
            preview = client.post(
                "/api/payroll/preview",
                headers=headers,
                json={
                    "user_id": partial_payslip["user_id"],
                    "payslip_id": partial_payslip["id"],
                    "company_name": company_name,
                    "month": partial_payslip["month"],
                    "year": partial_payslip["year"],
                    "earnings": partial_payslip["earnings"],
                    "deductions": partial_payslip["deductions"],
                    "employee_info": partial_payslip["employee_info"],
                    "days_present": partial_payslip["days_present"],
                    "days_on_leave": partial_payslip["days_on_leave"],
                    "lop_days": partial_payslip["lop_days"],
                    "total_working_days": partial_payslip["total_working_days"],
                    "total_paid_days": partial_payslip["total_paid_days"],
                },
            )
            assert preview.status_code == 200
            preview_text = _pdf_text(preview.data)
            assert "Employee PF" in preview_text
            assert "Professional Tax" in preview_text
            assert "Insurance" not in preview_text
            assert "TDS" not in preview_text
            assert "Employer PF" not in preview_text

            archive = client.post(
                "/api/payroll/payslips/bulk-download",
                headers=headers,
                json={"payslip_ids": [item["id"] for item in payslips]},
            )
            assert archive.status_code == 200
            with zipfile.ZipFile(io.BytesIO(archive.data)) as zipped:
                archive_text_by_name = {
                    name: _pdf_text(zipped.read(name))
                    for name in zipped.namelist()
                }
            assert len(archive_text_by_name) == 3
            partial_archive_text = next(
                text for name, text in archive_text_by_name.items()
                if f"EMP-VIS-3_2027_01_{partial_payslip['id']}" in name
            )
            assert "Employee PF" in partial_archive_text
            assert "Insurance" not in partial_archive_text
        finally:
            db.session.remove()
            db.drop_all()
