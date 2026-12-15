from unittest.mock import patch

from app import create_app
from app.extensions import db
from app.models import PayrollAuditLog, Payslip, SalaryStructure, SalaryTemplate, User
from app.roles import EMPLOYEE, FINANCE_ACCOUNTS
from app.routes.payroll import _preview_payload_for_user
from config import Config


def test_individual_salary_structure_publish_and_republish():
    class TestConfig(Config):
        SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
        SQLALCHEMY_TRACK_MODIFICATIONS = False
        TESTING = True
        JWT_SECRET_KEY = "test-jwt-secret-key-for-salary-publishing"

    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        try:
            finance = User(
                employee_code="FIN-01",
                full_name="Finance User",
                email="finance-publish@test.com",
                role=FINANCE_ACCOUNTS,
                company_name="Acknowledger First Pvt Ltd",
            )
            finance.set_password("test-password")
            first_employee = User(
                employee_code="EMP-01",
                full_name="First Employee",
                email="first-publish@test.com",
                role=EMPLOYEE,
                company_name="Acknowledger First Pvt Ltd",
            )
            second_employee = User(
                employee_code="EMP-02",
                full_name="Second Employee",
                email="second-publish@test.com",
                role=EMPLOYEE,
                company_name="Acknowledger First Pvt Ltd",
            )
            second_employee.set_password("test-password")
            first_employee.set_password("test-password")
            template = SalaryTemplate(
                name="Standard Salary",
                company_name="Acknowledger First Pvt Ltd",
                basic_pct=50,
                hra_pct=20,
                special_allowance_pct=20,
                other_allowance_pct=10,
            )
            db.session.add_all([finance, first_employee, second_employee, template])
            db.session.flush()
            first_structure = SalaryStructure(
                user_id=first_employee.id,
                salary_template_id=template.id,
                annual_ctc=600000,
            )
            second_structure = SalaryStructure(
                user_id=second_employee.id,
                annual_ctc=600000,
            )
            old_payslip = Payslip(
                user_id=first_employee.id,
                month=1,
                year=2026,
                company_name=first_employee.company_name,
                status="paid",
                gross_earnings=50000,
                total_deductions=5000,
                net_pay=45000,
                earnings=[],
                deductions=[],
            )
            db.session.add_all([first_structure, second_structure, old_payslip])
            db.session.commit()

            client = app.test_client()
            login = client.post(
                "/api/auth/login",
                json={"email": finance.email, "password": "test-password"},
            )
            assert login.status_code == 200
            headers = {"Authorization": f"Bearer {login.get_json()['access_token']}"}

            with patch("app.routes.payroll.send_push", return_value=True):
                first_publish = client.post(
                    f"/api/payroll/people/{first_employee.id}/salary-structure/publish",
                    headers=headers,
                )
                assert first_publish.status_code == 200
                assert first_publish.get_json()["publication_status"] == "Published"
                assert first_publish.get_json()["republished"] is False

                template.basic_pct = 55
                db.session.commit()
                attendance = {
                    "days_in_month": 30,
                    "present_days": 30,
                    "leave_days": 0,
                    "lop_days": 0,
                    "working_days": 30,
                    "paid_days": 30,
                }
                before_republish = _preview_payload_for_user(
                    first_employee,
                    1,
                    2026,
                    attendance=attendance,
                )
                basic_before_republish = next(
                    item for item in before_republish["earnings"] if item["name"] == "Basic Salary"
                )
                assert basic_before_republish["amount"] == 25000

                republish = client.post(
                    f"/api/payroll/people/{first_employee.id}/salary-structure/publish",
                    headers=headers,
                )
                assert republish.status_code == 200
                assert republish.get_json()["publication_status"] == "Republished"
                assert republish.get_json()["republished"] is True
                assert first_structure.employee_overrides["published_template_snapshot"]["basic_pct"] == 55

                template.basic_pct = 60
                db.session.commit()
                after_republish = _preview_payload_for_user(
                    first_employee,
                    1,
                    2026,
                    attendance=attendance,
                )
                basic_after_republish = next(
                    item for item in after_republish["earnings"] if item["name"] == "Basic Salary"
                )
                assert basic_after_republish["amount"] == 27500

            assignment = client.post(
                f"/api/payroll/templates/{template.id}/assign",
                headers=headers,
                json={"employee_ids": [second_employee.id]},
            )
            assert assignment.status_code == 200
            people = client.get("/api/payroll/people", headers=headers)
            assert people.status_code == 200
            people_by_id = {person["id"]: person for person in people.get_json()}
            assert people_by_id[first_employee.id]["salary_structure_publication_status"] == "Republished"
            assert people_by_id[second_employee.id]["salary_structure_publication_status"] == "Pending"

            second_publish = client.post(
                f"/api/payroll/people/{second_employee.id}/salary-structure/publish",
                headers=headers,
            )
            assert second_publish.status_code == 200
            assert second_publish.get_json()["publication_status"] == "Published"
            assert second_structure.employee_overrides["published_template_snapshot"]["basic_pct"] == 60
            assert first_structure.employee_overrides["published_template_snapshot"]["basic_pct"] == 55

            people = client.get("/api/payroll/people", headers=headers).get_json()
            people_by_id = {person["id"]: person for person in people}
            assert people_by_id[first_employee.id]["salary_structure_publication_status"] == "Republished"
            assert people_by_id[second_employee.id]["salary_structure_publication_status"] == "Published"

            publication_events = PayrollAuditLog.query.filter(
                PayrollAuditLog.employee_id == first_employee.id,
                PayrollAuditLog.action == "salary_structure_republished",
            ).all()
            assert len(publication_events) == 1
            assert publication_events[0].new_values["salary_template_values"]["basic_pct"] == 55

            preserved_payslip = db.session.get(Payslip, old_payslip.id)
            assert preserved_payslip.status == "paid"
            assert preserved_payslip.net_pay == 45000
            assert first_structure.salary_template_id == template.id
            assert second_structure.salary_template_id == template.id
        finally:
            db.session.remove()
            db.drop_all()
