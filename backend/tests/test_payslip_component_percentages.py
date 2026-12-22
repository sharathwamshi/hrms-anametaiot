import io

import pdfplumber

from app import create_app
from app.extensions import db
from app.models import Payslip, SalaryStructure, SalaryTemplate, User
from app.roles import EMPLOYEE, FINANCE_ACCOUNTS
from app.utils.reference_payslip_pdf import generate_reference_payslip_pdf
from config import Config


def test_payslip_edit_data_includes_configured_component_percentages():
    class TestConfig(Config):
        SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
        SQLALCHEMY_TRACK_MODIFICATIONS = False
        TESTING = True
        JWT_SECRET_KEY = "test-jwt-secret-key-for-component-rates"

    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        try:
            finance = User(
                employee_code="FIN-01",
                full_name="Finance User",
                email="finance-rates@test.com",
                role=FINANCE_ACCOUNTS,
                company_name="Acknowledger First Pvt Ltd",
            )
            finance.set_password("test-password")
            employee = User(
                employee_code="EMP-01",
                full_name="Payslip Employee",
                email="employee-rates@test.com",
                role=EMPLOYEE,
                company_name="Acknowledger First Pvt Ltd",
            )
            employee.set_password("test-password")
            db.session.add_all([finance, employee])
            db.session.flush()

            salary_template = SalaryTemplate(
                name="Configured Rates",
                company_name=employee.company_name,
                basic_pct=50,
                hra_pct=20,
                special_allowance_pct=20,
                other_allowance_pct=10,
                transport_pct=10,
                employee_pf_rate_pct=12,
                employer_pf_rate_pct=12,
                employer_pf_flat=9500,
            )
            db.session.add(salary_template)
            db.session.flush()
            db.session.add(SalaryStructure(
                user_id=employee.id,
                salary_template_id=salary_template.id,
                annual_ctc=800000,
                employee_overrides={
                    "component_percentages": {"basic_pct": 55},
                    "employee_pf_rate_pct": 8,
                    "employer_pf_rate_pct": 10,
                },
            ))
            payslip = Payslip(
                user_id=employee.id,
                month=12,
                year=2026,
                company_name=employee.company_name,
                employee_info={"full_name": employee.full_name},
                earnings=[],
                deductions=[],
                total_working_days=31,
                total_paid_days=31,
            )
            db.session.add(payslip)
            db.session.commit()

            client = app.test_client()
            login = client.post(
                "/api/auth/login",
                json={"email": finance.email, "password": "test-password"},
            )
            assert login.status_code == 200
            response = client.get(
                f"/api/payroll/payslip/{payslip.id}",
                headers={"Authorization": f"Bearer {login.get_json()['access_token']}"},
            )

            assert response.status_code == 200
            percentages = response.get_json()["employee_info"]["salary_component_percentages"]
            assert percentages["basic salary"] == {"percentage": 55, "basis": "monthly CTC"}
            assert percentages["hra"] == {"percentage": 20, "basis": "monthly CTC"}
            assert percentages["employee pf"] == {"percentage": 8, "basis": "Basic Salary"}
            assert percentages["employer pf"] == {"percentage": 10, "basis": "Basic Salary"}
            templates_response = client.get(
                "/api/payroll/templates",
                headers={"Authorization": f"Bearer {login.get_json()['access_token']}"},
            )
            assert templates_response.status_code == 200
            assert next(item for item in templates_response.get_json() if item["id"] == salary_template.id)["transport_pct"] == 10
            invalid_rate = client.post(
                "/api/payroll/templates",
                headers={"Authorization": f"Bearer {login.get_json()['access_token']}"},
                json={
                    "name": "Invalid Transport Rate",
                    "company_name": employee.company_name,
                    "transport_pct": 101,
                    "earnings_confirmed": True,
                    "deductions_confirmed": True,
                },
            )
            assert invalid_rate.status_code == 400

            from app.routes.payroll import _preview_payload_for_user

            preview = _preview_payload_for_user(employee, 12, 2026)
            assert preview["employee_info"]["salary_component_percentages"]["transport allowance"] == {
                "percentage": 10,
                "basis": "Basic Salary",
            }
            basic_salary = next(item for item in preview["earnings"] if item["name"] == "Basic Salary")
            transport_allowance = next(
                item for item in preview["earnings"] if item["name"] == "Transport Allowance"
            )
            assert basic_salary["amount"] == 36666.67
            assert transport_allowance["amount"] == 3666.67
            assert preview["gross_earnings"] == round(sum(item["amount"] for item in preview["earnings"]), 2)
            assert preview["net_pay"] == round(preview["gross_earnings"] - preview["total_deductions"], 2)
            from app.routes.payroll import _apply_payslip_payload

            edited_preview = {
                **preview,
                "earnings": [
                    {
                        **item,
                        "amount": 20000 if item["name"] == "Basic Salary" else (
                            0 if item["name"] == "Transport Allowance" else item["amount"]
                        ),
                    }
                    for item in preview["earnings"]
                ],
                "deductions": [
                    {
                        **item,
                        "amount": 0 if item["name"] == "Absent" else item["amount"],
                    }
                    for item in preview["deductions"]
                ],
            }
            edited_payslip = Payslip(user_id=employee.id)
            _apply_payslip_payload(edited_payslip, edited_preview, employee)
            edited_transport = next(
                item for item in edited_payslip.earnings if item["name"] == "Transport Allowance"
            )
            assert edited_transport["amount"] == 2000
            assert edited_payslip.gross_earnings == round(sum(item["amount"] for item in edited_payslip.earnings), 2)
            assert edited_payslip.net_pay == round(
                edited_payslip.gross_earnings - edited_payslip.total_deductions,
                2,
            )
            employer_pf = next(item for item in preview["deductions"] if item["name"] == "Employer PF")
            assert employer_pf["amount"] == 3666.67

            pdf = io.BytesIO()
            generate_reference_payslip_pdf(
                pdf,
                template=preview["template_snapshot"],
                employee_info=preview["employee_info"],
                month=preview["month"],
                year=preview["year"],
                earnings=preview["earnings"],
                deductions=preview["deductions"],
                days_present=0,
                days_on_leave=0,
                lop_days=0,
                total_working_days=31,
                total_paid_days=31,
                gross_earnings=preview["gross_earnings"],
                total_deductions=preview["total_deductions"],
                net_pay=preview["net_pay"],
            )
            with pdfplumber.open(pdf) as document:
                text = " ".join((document.pages[0].extract_text() or "").split())
            assert "Employer PF" in text
            assert "3,666.67" in text
            assert "Transport Allowance" in text
            assert "10%" not in text
            assert "of Basic" not in text
            assert "monthly CTC" not in text
        finally:
            db.session.remove()
            db.drop_all()
