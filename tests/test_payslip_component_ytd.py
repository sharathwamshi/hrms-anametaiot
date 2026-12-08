import sys
import unittest

sys.path.insert(0, ".")

from config import Config
from app import create_app
from app.extensions import db
from app.models import Payslip, User
from app.roles import EMPLOYEE, FINANCE_ACCOUNTS


class PayslipComponentYtdConfig(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    TESTING = True


class PayslipComponentYtdTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(PayslipComponentYtdConfig)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        self.finance = self._add_user("FIN1", "finance@test.com", FINANCE_ACCOUNTS)
        self.employee = self._add_user("EMP1", "employee@test.com", EMPLOYEE)
        db.session.add_all([
            Payslip(
                user_id=self.employee.id,
                month=5,
                year=2025,
                status="paid",
                earnings=[{"name": "Basic Salary", "amount": 2000}],
                deductions=[{"name": "Employee PF", "amount": 25}],
            ),
            Payslip(
                user_id=self.employee.id,
                month=12,
                year=2025,
                status="paid",
                earnings=[{"name": "Basic Pay", "amount": 300}],
                deductions=[{"name": "PF", "amount": 5}],
            ),
            Payslip(
                user_id=self.employee.id,
                month=1,
                year=2026,
                status="draft",
                earnings=[{"name": "Basic Salary", "amount": 1000}],
                deductions=[{"name": "Employee PF", "amount": 50}],
            ),
            Payslip(
                user_id=self.employee.id,
                month=3,
                year=2025,
                status="paid",
                earnings=[{"name": "Basic Salary", "amount": 500}],
            ),
        ])
        db.session.commit()

        self.client = self.app.test_client()
        self.finance_headers = self._login(self.finance)
        self.employee_headers = self._login(self.employee)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    @staticmethod
    def _add_user(code, email, role):
        user = User(
            employee_code=code,
            full_name=code,
            email=email,
            role=role,
            company_name="Ana Meta IoT",
        )
        user.set_password("test-password")
        db.session.add(user)
        db.session.flush()
        return user

    def _login(self, user):
        response = self.client.post(
            "/api/auth/login",
            json={"email": user.email, "password": "test-password"},
        )
        self.assertEqual(response.status_code, 200)
        return {"Authorization": f"Bearer {response.get_json()['access_token']}"}

    def test_ytd_totals_include_prior_financial_year_months_only(self):
        response = self.client.get(
            f"/api/payroll/people/{self.employee.id}/component-ytd",
            headers=self.finance_headers,
            query_string={"month": 1, "year": 2026},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["earnings"]["basic salary"], 2300)
        self.assertEqual(response.get_json()["deductions"]["employee pf"], 30)

    def test_ytd_endpoint_restricts_access_and_validates_period(self):
        url = f"/api/payroll/people/{self.employee.id}/component-ytd"
        self.assertEqual(
            self.client.get(
                url,
                headers=self.employee_headers,
                query_string={"month": 1, "year": 2026},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                url,
                headers=self.finance_headers,
                query_string={"month": 13, "year": 2026},
            ).status_code,
            400,
        )


if __name__ == "__main__":
    unittest.main()
