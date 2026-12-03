import io
import os

import pdfplumber

from app import create_app
from app.extensions import db
from app.models import Payslip, User
from app.roles import EMPLOYEE, FINANCE_ACCOUNTS
from app.utils.reference_payslip_pdf import generate_reference_payslip_pdf
from app.utils.payslip_templates import default_company_template
from config import Config


def test_all_company_layouts_use_shared_font_and_ana_meta_net_pay_layout():
    for company_name in ("Ana Meta IoT", "Acknowledger First Pvt Ltd", "Vkalpa Innovations"):
        pdf = io.BytesIO()
        generate_reference_payslip_pdf(
            pdf,
            template=default_company_template(company_name),
            employee_info={"full_name": "Test Employee", "employee_code": "TEST-01"},
            month=11,
            year=2026,
            earnings=[
                {"name": name, "amount": amount, "ytd": amount, "mtd": amount}
                for name, amount in (
                    ("Basic Salary", 20833.33),
                    ("HRA", 8333.33),
                    ("Special Allowance", 8333.33),
                    ("Other Allowance", 4166.67),
                    ("Transport", 0),
                )
            ],
            deductions=[
                {"name": name, "amount": amount, "ytd": amount, "mtd": amount}
                for name, amount in (
                    ("Employee PF", 2500),
                    ("Insurance", 0),
                    ("Professional Tax", 200),
                    ("TDS", 0),
                    ("Employer PF", 0),
                    ("Absent", 0),
                )
            ],
            days_present=20,
            days_on_leave=0,
            lop_days=2,
            total_working_days=22,
            total_paid_days=20,
            gross_earnings=41666.66,
            total_deductions=5200,
            net_pay=36466.66,
        )

        with pdfplumber.open(pdf) as document:
            page = document.pages[0]
            assert page.chars
            assert all("BitstreamVeraSans" in char["fontname"] for char in page.chars)
            text = " ".join((page.extract_text() or "").split())
            assert "Thirty Six Thousand Four Hundred Sixty Seven Rupees and Sixty Six Paise Only" in text
            if company_name == "Ana Meta IoT":
                words = page.extract_words()
                note = next(word for word in words if word["text"] == "Note*")
                disclaimer = next(word for word in words if word["text"] == "This")
                amount_label = next(word for word in words if word["text"] == "Amount")
                assert note["top"] > amount_label["top"]
                assert abs(note["top"] - disclaimer["top"]) < 2
                assert disclaimer["x0"] > note["x1"]


def test_vkalpa_header_uses_supplied_artwork_with_dynamic_pay_period():
    pdf = io.BytesIO()
    generate_reference_payslip_pdf(
        pdf,
        template={
            "layout_key": "vkalpa_innovations",
            "company_name": "Vkalpa Innovations",
            "address": "UB CITY, REGUS LEVEL 15",
            "logo_path": "assets/payslip_templates/vkalpa_innovations.png",
            "primary_color": "#073568",
            "accent_color": "#F5C400",
        },
        employee_info={"full_name": "Test Employee", "employee_code": "TEST-01"},
        month=12,
        year=2026,
        earnings=[],
        deductions=[],
        days_present=20,
        days_on_leave=0,
        lop_days=2,
        total_working_days=22,
        total_paid_days=20,
        gross_earnings=0,
        total_deductions=0,
        net_pay=0,
    )

    with pdfplumber.open(pdf) as document:
        page = document.pages[0]
        text = page.extract_text() or ""
        assert len(page.images) == 1
        assert "FOR THE MONTH OF DECEMBER" in text
        assert "01 Dec 2026 - 31 Dec 2026" in text


def test_existing_generated_vkalpa_pdf_is_refreshed(tmp_path):
    class TestConfig(Config):
        SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
        SQLALCHEMY_TRACK_MODIFICATIONS = False
        TESTING = True
        JWT_SECRET_KEY = "test-jwt-secret-key-for-payslip-refresh"
        PAYSLIP_FOLDER = str(tmp_path)

    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        try:
            finance = User(
                employee_code="FIN-01",
                full_name="Finance User",
                email="finance@test.com",
                role=FINANCE_ACCOUNTS,
                company_name="Vkalpa Innovations",
            )
            finance.set_password("test-password")
            employee = User(
                employee_code="EMP-01",
                full_name="Test Employee",
                email="employee@test.com",
                role=EMPLOYEE,
                company_name="Vkalpa Innovations",
            )
            employee.set_password("test-password")
            db.session.add_all([finance, employee])
            db.session.flush()

            old_pdf_key = "2026/12/1_old.pdf"
            payslip = Payslip(
                user_id=employee.id,
                month=12,
                year=2026,
                company_name="Vkalpa Innovations",
                employee_info={"full_name": "Test Employee", "employee_code": "EMP-01"},
                earnings=[],
                deductions=[],
                total_working_days=22,
                total_paid_days=20,
                days_present=20,
                days_on_leave=0,
                lop_days=2,
                gross_earnings=0,
                total_deductions=0,
                net_pay=0,
                pdf_path=old_pdf_key,
                template_snapshot=default_company_template("Vkalpa Innovations"),
            )
            db.session.add(payslip)
            db.session.commit()
            os.makedirs(tmp_path / "2026" / "12", exist_ok=True)
            (tmp_path / old_pdf_key).write_bytes(b"stale generated PDF")

            client = app.test_client()
            login = client.post(
                "/api/auth/login",
                json={"email": finance.email, "password": "test-password"},
            )
            assert login.status_code == 200
            response = client.get(
                f"/api/payroll/payslips/{payslip.id}/pdf?inline=1",
                headers={"Authorization": f"Bearer {login.get_json()['access_token']}"},
            )

            refreshed = db.session.get(Payslip, payslip.id)
            assert response.status_code == 200
            assert response.data.startswith(b"%PDF")
            assert refreshed.pdf_path != old_pdf_key
            assert refreshed.template_snapshot.get("_reference_pdf_render_version")
            assert refreshed.template_snapshot.get("_pdf_renderer_version")
            with pdfplumber.open(io.BytesIO(response.data)) as document:
                page = document.pages[0]
                text = page.extract_text() or ""
                assert len(page.images) == 1
                assert "FOR THE MONTH OF DECEMBER" in text
                assert "01 Dec 2026 - 31 Dec 2026" in text
        finally:
            db.session.remove()
            db.drop_all()
