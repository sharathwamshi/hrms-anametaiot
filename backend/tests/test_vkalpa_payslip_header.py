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
            employee_info={
                "full_name": "Test Employee",
                "employee_code": "TEST-01",
                "employment_type": "Full Time",
                "annual_ctc": 600000,
                "bank_account_name": "Confidential Holder",
                "salary_component_percentages": {
                    "basic salary": {"percentage": 50, "basis": "monthly CTC"},
                    "custom quarterly incentive": {"percentage": 10, "basis": "monthly CTC"},
                    "employer pf": {"percentage": 0, "basis": "Basic Salary"},
                },
            },
            month=11,
            year=2026,
            earnings=[
                {"name": name, "amount": amount, "ytd": amount, "mtd": amount}
                for name, amount in (
                    ("Basic Salary", 20833.33),
                    ("HRA", 8333.33),
                    ("Special Allowance", 8333.33),
                    ("Other Allowance", 4166.67),
                    ("Custom Quarterly Incentive", 1250),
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
            assert "Annual CTC" not in text
            assert "600,000.00" not in text
            assert "Bank Account Name" not in text
            assert "Confidential Holder" not in text
            assert "YTD" not in text
            assert "Component" in text
            assert text.count("Amount") >= 2
            assert "Current" not in text
            assert "MTD" not in text
            assert "Custom Quarterly Incentive" in text
            assert "%" not in text
            assert "monthly CTC" not in text
            assert "of Basic Salary" not in text
            assert "Payroll Cycle" in text
            assert "01-11-26 to 30-11-26" in text
            assert "From Date" not in text
            assert "To Date" not in text
            assert "Total Leaves" not in text
            assert "Pay Mode" not in text
            words = page.extract_words()
            earnings_title = next(
                word for word in words
                if word["text"] == "EARNINGS" and word["x0"] < page.width / 2
            )
            deductions_title = next(
                word for word in words
                if word["text"] == "DEDUCTIONS" and word["x0"] > page.width / 2
            )
            earnings_total = max(
                (
                    word for word in words
                    if word["text"] == "EARNINGS" and word["x0"] < page.width / 2
                ),
                key=lambda word: word["top"],
            )
            deductions_total = max(
                (
                    word for word in words
                    if word["text"] == "DEDUCTIONS" and word["x0"] > page.width / 2
                ),
                key=lambda word: word["top"],
            )
            assert abs(earnings_title["top"] - deductions_title["top"]) < 0.5
            assert abs(earnings_total["top"] - deductions_total["top"]) < 0.5
            pan = next(word for word in words if word["text"] == "PAN")
            account_number = next(word for word in words if word["text"] == "A/C")
            assert abs(pan["top"] - account_number["top"]) < 1
            if company_name == "Ana Meta IoT":
                words = page.extract_words()
                payslip_title = next(word for word in words if word["text"] == "PAYSLIP")
                month_label = next(word for word in words if word["text"] == "For")
                month_name = next(word for word in words if word["text"] == "November")
                assert abs(payslip_title["x0"] - 392) < 0.5
                assert abs(month_label["x0"] - payslip_title["x0"]) < 0.5
                assert abs(month_name["x0"] - payslip_title["x0"]) < 0.5
                assert payslip_title["x0"] > 384
                assert payslip_title["x1"] < page.width
                note = next(word for word in words if word["text"] == "Note*")
                disclaimer = next(word for word in words if word["text"] == "This")
                amount_label = next(word for word in words if word["text"] == "Amount")
                assert note["top"] > amount_label["top"]
                assert abs(note["top"] - disclaimer["top"]) < 2
                assert disclaimer["x0"] > note["x1"]
            elif company_name == "Acknowledger First Pvt Ltd":
                payslip_title = next(word for word in words if word["text"] == "PAYSLIP")
                month_label = next(word for word in words if word["text"] == "For")
                green_band = min(page.curves, key=lambda curve: curve["top"])
                blue_band = min(
                    (
                        rect for rect in page.rects
                        if rect["x0"] == 0 and rect["x1"] >= page.width - 1
                    ),
                    key=lambda rect: rect["top"],
                )
                assert (
                    green_band["top"]
                    <= payslip_title["top"]
                    < payslip_title["bottom"]
                    <= green_band["bottom"]
                )
                assert green_band["top"] < blue_band["top"] < month_label["top"]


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
        assert "01-12-26 to 31-12-26" in text


def test_shorter_deduction_table_has_clean_spacer_and_aligned_totals():
    pdf = io.BytesIO()
    generate_reference_payslip_pdf(
        pdf,
        template=default_company_template("Acknowledger First Pvt Ltd"),
        employee_info={"full_name": "Test Employee", "employee_code": "TEST-01"},
        month=12,
        year=2026,
        earnings=[
            {"name": name, "amount": amount, "mtd": amount}
            for name, amount in (
                ("Basic Salary", 100),
                ("HRA", 50),
                ("Special Allowance", 50),
                ("Other Allowance", 25),
                ("Transport Allowance", 25),
            )
        ],
        deductions=[
            {"name": name, "amount": amount, "mtd": amount}
            for name, amount in (
                ("Employee PF", 10),
                ("Professional Tax", 5),
                ("Employer PF", 5),
                ("Absent", 5),
            )
        ],
        days_present=20,
        days_on_leave=0,
        lop_days=0,
        total_working_days=22,
        total_paid_days=20,
        gross_earnings=250,
        total_deductions=25,
        net_pay=225,
    )

    with pdfplumber.open(pdf) as document:
        page = document.pages[0]
        words = page.extract_words()
        earnings_total = max(
            (
                word for word in words
                if word["text"] == "EARNINGS" and word["x0"] < page.width / 2
            ),
            key=lambda word: word["top"],
        )
        deductions_total = max(
            (
                word for word in words
                if word["text"] == "DEDUCTIONS" and word["x0"] > page.width / 2
            ),
            key=lambda word: word["top"],
        )
        deductions_title = next(
            word for word in words
            if word["text"] == "DEDUCTIONS" and word["x0"] > page.width / 2
        )
        assert abs(earnings_total["top"] - deductions_total["top"]) < 0.5
        assert all(
            component in (page.extract_text() or "")
            for component in ("Basic Salary", "Transport Allowance", "Employee PF", "Absent")
        )
        deduction_grid_lines = [
            line for line in page.lines
            if line["x0"] > page.width / 2
            and line["x1"] - line["x0"] > 150
            and deductions_title["bottom"] <= line["top"] <= deductions_total["top"]
        ]
        assert len(deduction_grid_lines) == 6
        assert all(line["linewidth"] >= 1.25 for line in deduction_grid_lines)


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
                template_snapshot={
                    **default_company_template("Vkalpa Innovations"),
                    "_reference_pdf_render_version": "reference-pdf-v10",
                    "_employer_pf_display_version": "percentage-v1",
                    "_pdf_renderer_version": "header-v2",
                },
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
            assert refreshed.template_snapshot.get("_reference_pdf_render_version") == "reference-pdf-v11"
            assert refreshed.template_snapshot.get("_employer_pf_display_version") == "amount-and-percentage-v2"
            assert refreshed.template_snapshot.get("_pdf_renderer_version")
            with pdfplumber.open(io.BytesIO(response.data)) as document:
                page = document.pages[0]
                text = page.extract_text() or ""
                assert len(page.images) == 1
                assert "FOR THE MONTH OF DECEMBER" in text
                assert "01 Dec 2026 - 31 Dec 2026" in text
                assert "01-12-26 to 31-12-26" in text
        finally:
            db.session.remove()
            db.drop_all()
