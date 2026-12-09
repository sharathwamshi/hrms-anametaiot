import sys
import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch

sys.path.insert(0, ".")

from sqlalchemy.exc import SQLAlchemyError

from config import Config
from app import create_app
from app.extensions import db
from app.models import Department, SalaryStructure, User
from app.roles import (
    ADMIN,
    EMPLOYEE,
    FINANCE_ACCOUNTS,
    HR,
    HR_EXECUTIVE,
    HR_OPERATIONS,
    MANAGER,
    OPERATIONS,
    SUPER_ADMIN,
)


class EmployeeCtcTestConfig(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    TESTING = True


class EmployeeCtcTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(EmployeeCtcTestConfig)
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()

        department = Department(name="Engineering")
        db.session.add(department)
        db.session.flush()
        self.hr = self.add_user("HR", "hr@test.com", HR_OPERATIONS, department.id)
        self.super_admin = self.add_user("SA", "super@test.com", SUPER_ADMIN, department.id)
        self.manager = self.add_user("MGR", "manager@test.com", MANAGER, department.id)
        self.finance = self.add_user("FIN", "finance@test.com", FINANCE_ACCOUNTS, department.id)
        self.operations = self.add_user("OPS", "operations@test.com", OPERATIONS, department.id)
        self.hr_user = self.add_user("HRUSER", "hr-role@test.com", HR, department.id)
        self.hr_executive = self.add_user("HREXEC", "hr-executive@test.com", HR_EXECUTIVE, department.id)
        self.admin = self.add_user("ADMIN", "admin@test.com", ADMIN, department.id)
        self.employee = self.add_user(
            "EMP", "employee@test.com", EMPLOYEE, department.id, manager_id=self.manager.id
        )
        db.session.commit()

        self.client = self.app.test_client()
        self.headers = {
            role: self.login(email)
            for role, email in (
                ("hr", "hr@test.com"),
                ("super_admin", "super@test.com"),
                ("manager", "manager@test.com"),
                ("finance", "finance@test.com"),
                ("operations", "operations@test.com"),
                ("hr_user", "hr-role@test.com"),
                ("hr_executive", "hr-executive@test.com"),
                ("admin", "admin@test.com"),
                ("employee", "employee@test.com"),
            )
        }

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    @staticmethod
    def add_user(code, email, role, department_id, manager_id=None):
        user = User(
            employee_code=code,
            full_name=code,
            email=email,
            role=role,
            department_id=department_id,
            manager_id=manager_id,
            date_of_joining=date(2024, 1, 1),
        )
        user.set_password("password")
        db.session.add(user)
        db.session.flush()
        return user

    def login(self, email):
        response = self.client.post(
            "/api/auth/login",
            json={"email": email, "password": "password"},
        )
        self.assertEqual(response.status_code, 200)
        return {"Authorization": f"Bearer {response.get_json()['access_token']}"}

    @staticmethod
    def employee_payload(**overrides):
        payload = {
            "employee_code": "NEW1",
            "full_name": "New Employee",
            "email": "new@test.com",
            "password": "password",
            "role": EMPLOYEE,
        }
        payload.update(overrides)
        return payload

    def create_employee(self, role="hr", **overrides):
        return self.client.post(
            "/api/employees",
            headers=self.headers[role],
            json=self.employee_payload(**overrides),
        )

    def test_create_and_retrieve_ctc_for_authorized_admins(self):
        for role, code, email in (
            ("hr", "NEW1", "new@test.com"),
            ("super_admin", "NEW2", "new2@test.com"),
        ):
            with self.subTest(role=role):
                response = self.create_employee(
                    role,
                    employee_code=code,
                    email=email,
                    annual_ctc=600000,
                )
                self.assertEqual(response.status_code, 201)
                employee_id = response.get_json()["id"]
                self.assertNotIn("annual_ctc", response.get_json())
                structure = SalaryStructure.query.filter_by(user_id=employee_id).one()
                self.assertEqual(structure.annual_ctc, Decimal("600000.00"))

                for accessor in ("hr", "super_admin", "finance", "operations"):
                    result = self.client.get(
                        f"/api/employees/{employee_id}/compensation",
                        headers=self.headers[accessor],
                    )
                    self.assertEqual(result.status_code, 200)
                    self.assertEqual(result.get_json()["annual_ctc"], "600000.00")

                self.assertNotIn(
                    "annual_ctc",
                    self.client.get(
                        f"/api/employees/{employee_id}",
                        headers=self.headers["hr"],
                    ).get_json(),
                )

    def test_manager_can_set_ctc_and_shift_when_onboarding_direct_reports(self):
        shifts = ("08:00-17:00", "09:30-18:30")
        for index, shift in enumerate(shifts, start=1):
            with self.subTest(shift=shift):
                response = self.create_employee(
                    "manager",
                    employee_code=f"MCTC{index}",
                    email=f"manager-created-{index}@test.com",
                    manager_id=self.hr.id,
                    annual_ctc=600000 * index,
                    work_shift=shift,
                )
                self.assertEqual(response.status_code, 201)
                employee_id = response.get_json()["id"]
                employee = db.session.get(User, employee_id)
                self.assertEqual(employee.manager_id, self.manager.id)
                self.assertEqual(employee.work_shift, shift)
                self.assertEqual(response.get_json()["work_shift"], shift)
                expected_buffer = 15 if shift == "08:00-17:00" else None
                self.assertEqual(employee.work_shift_buffer_minutes, expected_buffer)
                self.assertEqual(response.get_json()["work_shift_buffer_minutes"], expected_buffer)
                self.assertEqual(
                    SalaryStructure.query.filter_by(user_id=employee_id).one().annual_ctc,
                    Decimal(f"{600000 * index}.00"),
                )
                self.assertEqual(
                    self.client.get(
                        f"/api/employees/{employee_id}/compensation",
                        headers=self.headers["manager"],
                    ).status_code,
                    200,
                )
                self.assertEqual(
                    self.client.put(
                        f"/api/employees/{employee_id}",
                        headers=self.headers["manager"],
                        json={"annual_ctc": 900000},
                    ).status_code,
                    403,
                )

    def test_manager_can_create_employee_with_unassigned_department(self):
        response = self.create_employee(
            "manager",
            employee_code="MCTC-NODEPT",
            email="manager-created-nodept@test.com",
            department_id="",
        )

        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.get_json()["department_id"])

        invalid_department = self.create_employee(
            "manager",
            employee_code="MCTC-BADDEPT",
            email="manager-created-baddept@test.com",
            department_id="not-a-department",
        )
        self.assertEqual(invalid_department.status_code, 400)

    def test_manager_can_edit_direct_report_shift_and_buffer(self):
        response = self.client.put(
            f"/api/employees/{self.employee.id}",
            headers=self.headers["manager"],
            json={
                "work_shift": "08:00-17:00",
                "work_shift_buffer_minutes": 10,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["work_shift"], "08:00-17:00")
        self.assertEqual(response.get_json()["work_shift_buffer_minutes"], 10)

        updated = self.client.put(
            f"/api/employees/{self.employee.id}",
            headers=self.headers["manager"],
            json={"work_shift_buffer_minutes": 5},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["work_shift_buffer_minutes"], 5)

        invalid = self.client.put(
            f"/api/employees/{self.employee.id}",
            headers=self.headers["manager"],
            json={"work_shift_buffer_minutes": 7},
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(db.session.get(User, self.employee.id).work_shift_buffer_minutes, 5)

        changed_shift = self.client.put(
            f"/api/employees/{self.employee.id}",
            headers=self.headers["manager"],
            json={"work_shift": "09:30-18:30"},
        )
        self.assertEqual(changed_shift.status_code, 200)
        self.assertIsNone(changed_shift.get_json()["work_shift_buffer_minutes"])

    def test_non_report_manager_cannot_assign_employee_shift_buffer(self):
        created = self.create_employee(employee_code="UNASSIGNED", email="unassigned@test.com")
        response = self.client.put(
            f"/api/employees/{created.get_json()['id']}",
            headers=self.headers["manager"],
            json={"work_shift": "08:00-17:00", "work_shift_buffer_minutes": 10},
        )
        self.assertEqual(response.status_code, 403)

    def test_manager_can_create_and_update_employment_type_and_manual_shift(self):
        response = self.create_employee(
            "manager",
            employee_code="MANUAL1",
            email="manual1@test.com",
            employee_category="part_time",
            work_shift="10:00-19:00",
        )
        self.assertEqual(response.status_code, 201)
        employee_id = response.get_json()["id"]
        employee = db.session.get(User, employee_id)
        self.assertEqual(employee.employee_category, "part_time")
        self.assertEqual(employee.work_shift, "10:00-19:00")
        self.assertEqual(response.get_json()["employee_category"], "part_time")

        updated = self.client.put(
            f"/api/employees/{employee_id}",
            headers=self.headers["manager"],
            json={"employee_category": "internship", "work_shift": "11:30-20:30"},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["employee_category"], "internship")
        self.assertEqual(updated.get_json()["work_shift"], "11:30-20:30")

        for invalid_shift in ("7:00-16:00", "10:00-10:00", "invalid"):
            with self.subTest(work_shift=invalid_shift):
                rejected = self.create_employee(
                    employee_code=f"BAD-{invalid_shift}",
                    email=f"bad-{invalid_shift}@test.com",
                    work_shift=invalid_shift,
                )
                self.assertEqual(rejected.status_code, 400)

        invalid_category = self.create_employee(
            employee_code="BAD-CATEGORY",
            email="bad-category@test.com",
            employee_category="temporary",
        )
        self.assertEqual(invalid_category.status_code, 400)

    def test_employee_creation_rejects_unsupported_shift(self):
        response = self.create_employee(
            employee_code="BADSHIFT",
            email="badshift@test.com",
            work_shift="7:00-16:00",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(User.query.filter_by(employee_code="BADSHIFT").first())

    def test_early_shift_rejects_invalid_buffer_on_creation(self):
        response = self.create_employee(
            employee_code="BADBUFFER",
            email="badbuffer@test.com",
            work_shift="08:00-17:00",
            work_shift_buffer_minutes=20,
        )
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(User.query.filter_by(employee_code="BADBUFFER").first())

    def test_creation_without_ctc_and_zero_ctc_are_supported(self):
        omitted = self.create_employee()
        self.assertEqual(omitted.status_code, 201)
        self.assertIsNone(
            SalaryStructure.query.filter_by(user_id=omitted.get_json()["id"]).first()
        )

        empty = self.create_employee(
            employee_code="NEW2",
            email="new2@test.com",
            annual_ctc="",
        )
        self.assertEqual(empty.status_code, 201)
        self.assertIsNone(
            SalaryStructure.query.filter_by(user_id=empty.get_json()["id"]).first()
        )

        zero = self.create_employee(
            employee_code="NEW3",
            email="new3@test.com",
            annual_ctc=0,
        )
        self.assertEqual(zero.status_code, 201)
        structure = SalaryStructure.query.filter_by(user_id=zero.get_json()["id"]).one()
        self.assertEqual(structure.annual_ctc, Decimal("0.00"))

    def test_update_and_clear_ctc_using_employee_update_flow(self):
        create = self.create_employee(annual_ctc=600000)
        employee_id = create.get_json()["id"]

        update = self.client.put(
            f"/api/employees/{employee_id}",
            headers=self.headers["hr"],
            json={"full_name": "Updated Name", "annual_ctc": 720000},
        )
        self.assertEqual(update.status_code, 200)
        self.assertEqual(update.get_json()["full_name"], "Updated Name")
        self.assertNotIn("annual_ctc", update.get_json())
        self.assertEqual(
            SalaryStructure.query.filter_by(user_id=employee_id).one().annual_ctc,
            Decimal("720000.00"),
        )

        super_admin_update = self.client.put(
            f"/api/employees/{employee_id}",
            headers=self.headers["super_admin"],
            json={"annual_ctc": 750000},
        )
        self.assertEqual(super_admin_update.status_code, 200)
        self.assertEqual(
            SalaryStructure.query.filter_by(user_id=employee_id).one().annual_ctc,
            Decimal("750000.00"),
        )

        clear = self.client.put(
            f"/api/employees/{employee_id}",
            headers=self.headers["hr"],
            json={"annual_ctc": None},
        )
        self.assertEqual(clear.status_code, 200)
        self.assertIsNone(
            SalaryStructure.query.filter_by(user_id=employee_id).one().annual_ctc
        )
        self.assertIsNone(
            self.client.get(
                f"/api/employees/{employee_id}/compensation",
                headers=self.headers["hr"],
            ).get_json()["annual_ctc"]
        )

    def test_invalid_and_negative_ctc_are_rejected_on_create_and_update(self):
        invalid_values = [-1, "invalid", "NaN", "Infinity", "-Infinity", True]
        for index, value in enumerate(invalid_values):
            with self.subTest(value=value):
                response = self.create_employee(
                    employee_code=f"BAD{index}",
                    email=f"bad{index}@test.com",
                    annual_ctc=value,
                )
                self.assertEqual(response.status_code, 400)
                self.assertIsNone(User.query.filter_by(employee_code=f"BAD{index}").first())

                response = self.client.put(
                    f"/api/employees/{self.employee.id}",
                    headers=self.headers["hr"],
                    json={"annual_ctc": value},
                )
                self.assertEqual(response.status_code, 400)
                self.assertIsNone(
                    SalaryStructure.query.filter_by(user_id=self.employee.id).first()
                )

        rounded = self.create_employee(
            employee_code="ROUND",
            email="round@test.com",
            annual_ctc="100.125",
        )
        self.assertEqual(rounded.status_code, 201)
        self.assertEqual(
            SalaryStructure.query.filter_by(user_id=rounded.get_json()["id"]).one().annual_ctc,
            Decimal("100.13"),
        )

    def test_employee_cannot_read_or_change_ctc(self):
        for role in ("employee",):
            with self.subTest(role=role):
                read = self.client.get(
                    f"/api/employees/{self.employee.id}/compensation",
                    headers=self.headers[role],
                )
                update = self.client.put(
                    f"/api/employees/{self.employee.id}",
                    headers=self.headers[role],
                    json={"annual_ctc": 700000},
                )
                create = self.create_employee(
                    role,
                    employee_code=f"DENY{role}",
                    email=f"deny-{role}@test.com",
                    annual_ctc=700000,
                )
                self.assertEqual(read.status_code, 403)
                self.assertEqual(update.status_code, 403)
                self.assertEqual(create.status_code, 403)

        manager_read = self.client.get(
            f"/api/employees/{self.employee.id}/compensation",
            headers=self.headers["manager"],
        )
        manager_update = self.client.put(
            f"/api/employees/{self.employee.id}",
            headers=self.headers["manager"],
            json={"annual_ctc": 700000},
        )
        self.assertEqual(manager_read.status_code, 200)
        self.assertEqual(manager_update.status_code, 403)

        self.assertIsNone(
            SalaryStructure.query.filter_by(user_id=self.employee.id).first()
        )

    def test_ctc_management_roles_can_edit_and_clear_through_compensation_api(self):
        expected_roles = (
            "hr", "super_admin", "manager", "finance", "operations",
            "hr_user", "hr_executive",
        )
        for role in expected_roles:
            with self.subTest(role=role):
                cleared = self.client.delete(
                    f"/api/employees/{self.employee.id}/compensation",
                    headers=self.headers[role],
                )
                self.assertEqual(cleared.status_code, 200)
                read = self.client.get(
                    f"/api/employees/{self.employee.id}/compensation",
                    headers=self.headers[role],
                )
                self.assertEqual(read.status_code, 200)
                self.assertIsNone(read.get_json()["annual_ctc"])

                updated = self.client.put(
                    f"/api/employees/{self.employee.id}/compensation",
                    headers=self.headers[role],
                    json={"annual_ctc": 700000},
                )
                self.assertEqual(updated.status_code, 200)
                self.assertEqual(updated.get_json()["annual_ctc"], "700000.00")
                self.assertEqual(
                    SalaryStructure.query.filter_by(user_id=self.employee.id).one().annual_ctc,
                    Decimal("700000.00"),
                )

        deleted = self.client.delete(
            f"/api/employees/{self.employee.id}/compensation",
            headers=self.headers["finance"],
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertIsNone(deleted.get_json()["annual_ctc"])
        structure = SalaryStructure.query.filter_by(user_id=self.employee.id).one()
        self.assertIsNone(structure.annual_ctc)

    def test_only_super_admin_can_manage_higher_official_ctc(self):
        denied_create = self.client.post(
            "/api/employees",
            headers=self.headers["hr"],
            json=self.employee_payload(
                employee_code="HIGH",
                email="higher-official@test.com",
                role=MANAGER,
                annual_ctc=800000,
            ),
        )
        self.assertEqual(denied_create.status_code, 403, denied_create.get_json())
        created = self.client.post(
            "/api/employees",
            headers=self.headers["super_admin"],
            json=self.employee_payload(
                employee_code="HIGH",
                email="higher-official@test.com",
                role=MANAGER,
            ),
        )
        self.assertEqual(created.status_code, 201, created.get_json())
        target = User.query.filter_by(employee_code="HIGH").one()

        for role in ("hr", "manager", "finance", "operations", "hr_user", "hr_executive", "admin"):
            with self.subTest(role=role):
                read = self.client.get(
                    f"/api/employees/{target.id}/compensation",
                    headers=self.headers[role],
                )
                update = self.client.put(
                    f"/api/employees/{target.id}/compensation",
                    headers=self.headers[role],
                    json={"annual_ctc": 900000},
                )
                delete = self.client.delete(
                    f"/api/employees/{target.id}/compensation",
                    headers=self.headers[role],
                )
                self.assertEqual(read.status_code, 403)
                self.assertEqual(update.status_code, 403)
                self.assertEqual(delete.status_code, 403)

        self.assertEqual(
            self.client.put(
                f"/api/employees/{target.id}/compensation",
                headers=self.headers["super_admin"],
                json={"annual_ctc": 900000},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.delete(
                f"/api/employees/{target.id}/compensation",
                headers=self.headers["super_admin"],
            ).status_code,
            200,
        )
        for method, json_data in (
            ("get", None),
            ("put", {"annual_ctc": 500000}),
            ("delete", None),
        ):
            response = getattr(self.client, method)(
                f"/api/employees/{self.manager.id}/compensation",
                headers=self.headers["manager"],
                **({"json": json_data} if json_data else {}),
            )
            self.assertEqual(response.status_code, 403)

    def test_manager_ctc_access_is_limited_to_direct_reports(self):
        other = self.create_employee(employee_code="OTHER", email="other@test.com").get_json()
        for method, url, kwargs in (
            ("get", f"/api/employees/{other['id']}/compensation", {}),
            ("put", f"/api/employees/{other['id']}/compensation", {"json": {"annual_ctc": 500000}}),
            ("delete", f"/api/employees/{other['id']}/compensation", {}),
        ):
            response = getattr(self.client, method)(
                url,
                headers=self.headers["manager"],
                **kwargs,
            )
            self.assertEqual(response.status_code, 403)

    def test_ctc_endpoint_rejects_invalid_values_and_delete_preserves_salary_row(self):
        for value in (-1, "Infinity", True):
            response = self.client.put(
                f"/api/employees/{self.employee.id}/compensation",
                headers=self.headers["finance"],
                json={"annual_ctc": value},
            )
            self.assertEqual(response.status_code, 400)
        wrong_fields = self.client.put(
            f"/api/employees/{self.employee.id}/compensation",
            headers=self.headers["finance"],
            json={"annual_ctc": 600000, "role": MANAGER},
        )
        self.assertEqual(wrong_fields.status_code, 400)

        self.client.put(
            f"/api/employees/{self.employee.id}/compensation",
            headers=self.headers["finance"],
            json={"annual_ctc": 600000},
        )
        deleted = self.client.delete(
            f"/api/employees/{self.employee.id}/compensation",
            headers=self.headers["operations"],
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertIsNotNone(SalaryStructure.query.filter_by(user_id=self.employee.id).first())

    def test_general_employee_responses_never_expose_ctc(self):
        created = self.create_employee(annual_ctc=600000)
        employee_id = created.get_json()["id"]

        detail = self.client.get(
            f"/api/employees/{employee_id}",
            headers=self.headers["manager"],
        )
        rows = self.client.get("/api/employees", headers=self.headers["manager"])
        self.assertNotIn("annual_ctc", detail.get_json())
        self.assertTrue(all("annual_ctc" not in row for row in rows.get_json()))

    def test_manager_assignment_create_edit_clear_and_manager_options(self):
        self.manager.full_name = "Morgan Manager"
        second_manager = self.add_user(
            "MGR2", "manager2@test.com", MANAGER, self.manager.department_id
        )
        second_manager.full_name = "Taylor Manager"
        db.session.commit()

        options = self.client.get(
            "/api/employees/managers",
            headers=self.headers["hr"],
        )
        self.assertEqual(options.status_code, 200)
        self.assertEqual(
            {manager["full_name"] for manager in options.get_json()},
            {"Morgan Manager", "Taylor Manager"},
        )
        self.assertTrue(
            all("employee_code" not in manager for manager in options.get_json())
        )

        created = self.create_employee(manager_id=str(self.manager.id))
        self.assertEqual(created.status_code, 201)
        employee_id = created.get_json()["id"]
        self.assertEqual(created.get_json()["manager_id"], self.manager.id)
        self.assertEqual(created.get_json()["manager_name"], "Morgan Manager")

        listed = self.client.get("/api/employees", headers=self.headers["hr"])
        listed_employee = next(
            employee for employee in listed.get_json() if employee["id"] == employee_id
        )
        self.assertEqual(listed_employee["manager_name"], "Morgan Manager")

        updated = self.client.put(
            f"/api/employees/{employee_id}",
            headers=self.headers["hr"],
            json={"manager_id": str(second_manager.id)},
        )
        self.assertEqual(updated.status_code, 200)
        refreshed = self.client.get(
            f"/api/employees/{employee_id}",
            headers=self.headers["hr"],
        )
        self.assertEqual(refreshed.get_json()["manager_id"], second_manager.id)
        self.assertEqual(refreshed.get_json()["manager_name"], "Taylor Manager")

        cleared = self.client.put(
            f"/api/employees/{employee_id}",
            headers=self.headers["hr"],
            json={"manager_id": None},
        )
        self.assertEqual(cleared.status_code, 200)
        self.assertIsNone(cleared.get_json()["manager_id"])

    def test_manager_assignment_rejects_non_managers_and_keeps_manager_onboarding(self):
        invalid = self.create_employee(manager_id=self.hr.id)
        self.assertEqual(invalid.status_code, 400)

        self.assertEqual(
            self.client.put(
                f"/api/employees/{self.employee.id}",
                headers=self.headers["hr"],
                json={"manager_id": self.employee.id},
            ).status_code,
            400,
        )

        manager_created = self.create_employee(
            role="manager",
            employee_code="MGR3",
            email="manager3@test.com",
            manager_id=self.hr.id,
        )
        self.assertEqual(manager_created.status_code, 201)
        self.assertEqual(manager_created.get_json()["manager_id"], self.manager.id)

    def test_ctc_only_structure_does_not_count_as_payroll_structure(self):
        created = self.create_employee(annual_ctc=600000)
        employee_id = created.get_json()["id"]

        coverage = self.client.get(
            "/api/payroll/coverage",
            headers=self.headers["finance"],
        ).get_json()
        row = next(person for person in coverage["people"] if person["id"] == employee_id)
        self.assertFalse(row["has_structure"])
        self.assertEqual(row["payroll_state"], "missing")

        payroll = self.client.post(
            "/api/payroll/generate",
            headers=self.headers["finance"],
            json={"month": 10, "year": 2026},
        )
        self.assertEqual(payroll.status_code, 200)
        self.assertNotIn(employee_id, {item["user_id"] for item in payroll.get_json()["generated"]})
        skipped = next(item for item in payroll.get_json()["skipped"] if item["user_id"] == employee_id)
        self.assertEqual(skipped["reason"], "No complete salary structure is assigned.")

    def test_failed_ctc_persistence_rolls_back_employee_creation(self):
        with patch.object(db.session, "commit", side_effect=SQLAlchemyError("simulated failure")):
            response = self.create_employee(annual_ctc=600000)

        self.assertEqual(response.status_code, 500)
        self.assertIsNone(User.query.filter_by(employee_code="NEW1").first())
        self.assertIsNone(
            SalaryStructure.query.join(User).filter(User.employee_code == "NEW1").first()
        )


if __name__ == "__main__":
    unittest.main()
