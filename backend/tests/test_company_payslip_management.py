import io
import os
import sys
import tempfile

sys.path.insert(0, ".")

from config import Config

_payslip_tmp = tempfile.TemporaryDirectory(prefix="hrms-payslips-")


class TestConfig(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    TESTING = True
    PAYSLIP_FOLDER = _payslip_tmp.name


from app import create_app
from app.extensions import db
from app.models import Payslip, SalaryStructure, SalaryTemplate, User
from app.utils.payslip_pdf import COMPANY_THEMES
import pdfplumber
from app.roles import (
    CONTRACT_EMPLOYEE,
    EMPLOYEE,
    FINANCE_ACCOUNTS,
    HR_OPERATIONS,
    HR_RECRUITER,
    MANAGER,
    OPERATIONS,
)

app = create_app(TestConfig)


def check(label, condition, detail=""):
    print(f"[{'PASS' if condition else 'FAIL'}] {label} {detail}")
    if not condition:
        raise SystemExit(f"Stopped at: {label}")


def create_user(code, name, role):
    user = User(
        employee_code=code,
        full_name=name,
        email=f"{code.lower()}@test.com",
        role=role,
    )
    user.set_password("test-password")
    db.session.add(user)
    db.session.flush()
    return user


with app.app_context():
    db.create_all()
    finance = create_user("FIN1", "Finance User", FINANCE_ACCOUNTS)
    operations = create_user("OPS1", "Operations User", OPERATIONS)
    employee = create_user("EMP1", "Payslip Employee", EMPLOYEE)
    other_employee = create_user("EMP2", "Other Employee", EMPLOYEE)
    manager = create_user("MGR1", "Manager User", MANAGER)
    employee.manager_id = manager.id
    readonly_users = [
        create_user("HR1", "HR Operations User", HR_OPERATIONS),
        manager,
        create_user("REC1", "Recruiter User", HR_RECRUITER),
        create_user("CON1", "Contract User", CONTRACT_EMPLOYEE),
    ]
    db.session.commit()

    client = app.test_client()

    def login(user):
        response = client.post(
            "/api/auth/login",
            json={"email": user.email, "password": "test-password"},
        )
        check(f"login {user.role}", response.status_code == 200)
        return {"Authorization": f"Bearer {response.get_json()['access_token']}"}

    finance_headers = login(finance)
    operations_headers = login(operations)
    employee_headers = login(employee)
    other_employee_headers = login(other_employee)
    readonly_headers = [login(user) for user in readonly_users]

    initial = {
        "user_id": employee.id,
        "month": 6,
        "year": 2026,
        "company_name": "Acknowledger First Pvt Ltd",
        "employee_info": {
            "pan": "ABCDE1234F",
            "pf_number": "PF-100",
            "bank_name": "Example Bank",
            "bank_account_number": "123456789",
            "pay_mode": "Bank Transfer",
            "location": "Bengaluru",
        },
        "total_working_days": 30,
        "total_paid_days": 29,
        "days_present": 28,
        "lop_days": 1,
        "earnings": [
            {"name": "Basic Salary", "amount": 1000},
            {"name": "Custom Project Bonus", "amount": 500},
        ],
        "deductions": [{"name": "Custom Deduction", "amount": 125}],
    }
    wrong_company = {**initial, "company_name": "Ana Meta IoT"}
    check("payslip creation rejects an employee-company mismatch", client.post(
        "/api/payroll/payslips", headers=finance_headers, json=wrong_company,
    ).status_code == 400)
    response = client.post("/api/payroll/payslips", headers=finance_headers, json=initial)
    check("Finance creates a draft payslip", response.status_code == 201, response.get_json())
    draft = response.get_json()
    payslip_id = draft["id"]
    team_template = SalaryTemplate(
        name="Direct Report Template",
        company_name="Acknowledger First Pvt Ltd",
        created_by=finance.id,
    )
    other_template = SalaryTemplate(
        name="Other Employee Template",
        company_name="Acknowledger First Pvt Ltd",
        created_by=finance.id,
    )
    db.session.add_all([team_template, other_template])
    db.session.flush()
    db.session.add_all([
        SalaryStructure(user_id=employee.id, salary_template_id=team_template.id),
        SalaryStructure(user_id=other_employee.id, salary_template_id=other_template.id),
    ])
    db.session.commit()
    manager_headers = readonly_headers[1]
    team_people = client.get("/api/payroll/manager/people", headers=manager_headers)
    check(
        "Manager sees only active direct reports",
        team_people.status_code == 200
        and [person["id"] for person in team_people.get_json()] == [employee.id],
    )
    team_templates = client.get("/api/payroll/manager/templates", headers=manager_headers)
    check(
        "Manager sees only templates assigned to direct reports",
        team_templates.status_code == 200
        and [item["id"] for item in team_templates.get_json()] == [team_template.id],
    )
    team_payslips = client.get("/api/payroll/manager/payslips", headers=manager_headers)
    check(
        "Manager can see a direct report's draft payslip",
        team_payslips.status_code == 200
        and [item["id"] for item in team_payslips.get_json()] == [payslip_id],
    )
    check("Employee cannot access manager template data", client.get(
        "/api/payroll/manager/templates", headers=employee_headers,
    ).status_code == 403)
    check("earnings and deductions total correctly", draft["gross_earnings"] == 1500 and draft["total_deductions"] == 125)
    check("net pay and amount in words are calculated", draft["net_pay"] == 1375 and "One Thousand Three Hundred Seventy Five" in draft["amount_in_words"])
    check("company assignment defaults to AFPL", draft["company_name"] == "Acknowledger First Pvt Ltd")
    check("each supported company has a distinct payslip palette", len({tuple(map(str, theme)) for theme in COMPANY_THEMES.values()}) == 3)
    check("created PDF is kept in private storage", draft["pdf_path"] and not draft["pdf_path"].startswith("/static/"))
    private_pdf = os.path.join(TestConfig.PAYSLIP_FOLDER, draft["pdf_path"])
    check("generated PDF exists", os.path.isfile(private_pdf))
    with pdfplumber.open(private_pdf) as document:
        pdf_text = document.pages[0].extract_text()
        check("generated PDF is A4 and includes company and amount words", abs(document.pages[0].width - 595.28) < 1 and "Acknowledger First Pvt Ltd" in pdf_text and "One Thousand Three Hundred Seventy Five Rupees" in pdf_text)
        check(
            "payslip shows a combined payroll cycle and relevant payroll details",
            "Total Working Days" in pdf_text
            and "Payroll Cycle" in pdf_text
            and "01-06-26 to 30-06-26" in pdf_text
            and "Total Paid Days" in pdf_text
            and "From Date" not in pdf_text
            and "To Date" not in pdf_text
            and "Total Leaves" not in pdf_text
            and "Pay Mode" not in pdf_text,
        )

    os.remove(private_pdf)
    inline_pdf_response = client.get(
        f"/api/payroll/payslips/{payslip_id}/pdf?inline=1", headers=finance_headers,
    )
    regenerated_payslip = db.session.get(Payslip, payslip_id)
    regenerated_pdf = os.path.join(TestConfig.PAYSLIP_FOLDER, regenerated_payslip.pdf_path)
    check(
        "missing generated PDF is regenerated for preview",
        inline_pdf_response.status_code == 200
        and inline_pdf_response.mimetype == "application/pdf"
        and "inline" in inline_pdf_response.headers.get("Content-Disposition", "")
        and inline_pdf_response.data.startswith(b"%PDF")
        and os.path.isfile(regenerated_pdf),
    )
    inline_pdf_response.close()
    downloaded_pdf_response = client.get(
        f"/api/payroll/payslips/{payslip_id}/pdf", headers=finance_headers,
    )
    check(
        "regenerated PDF downloads as an attachment",
        downloaded_pdf_response.status_code == 200
        and "attachment" in downloaded_pdf_response.headers.get("Content-Disposition", ""),
    )
    downloaded_pdf_response.close()

    negative_amount = {
        **initial,
        "month": 10,
        "earnings": [{"name": "Invalid negative", "amount": -1}],
    }
    check("negative amounts are rejected", client.post(
        "/api/payroll/payslips", headers=finance_headers, json=negative_amount,
    ).status_code == 400)

    response = client.get(f"/api/payroll/payslips/{employee.id}", headers=employee_headers)
    check("employee cannot see a draft", response.status_code == 200 and response.get_json() == [])
    check("employee cannot fetch a draft directly", client.get(f"/api/payroll/payslip/{payslip_id}", headers=employee_headers).status_code == 403)
    check("employee cannot download a draft", client.get(f"/api/payroll/payslips/{payslip_id}/pdf", headers=employee_headers).status_code == 403)
    check("employee cannot list another employee's payslips", client.get(f"/api/payroll/payslips/{other_employee.id}", headers=employee_headers).status_code == 403)
    check("employee cannot access management company selection", client.get(
        "/api/payroll/companies", headers=employee_headers,
    ).status_code == 403)
    for endpoint in ("/api/payroll/people", "/api/payroll/coverage", "/api/payroll/templates"):
        check(f"employee cannot access management API {endpoint}", client.get(
            endpoint, headers=employee_headers,
        ).status_code == 403)
    for role_user, headers in zip(readonly_users, readonly_headers):
        list_response = client.get("/api/payroll/payslips", headers=headers)
        check(f"{role_user.role} cannot see drafts in list", list_response.status_code == 200 and list_response.get_json() == [])
        check(f"{role_user.role} cannot fetch a draft directly", client.get(
            f"/api/payroll/payslip/{payslip_id}", headers=headers,
        ).status_code == 403)
        check(f"{role_user.role} cannot download a draft", client.get(
            f"/api/payroll/payslips/{payslip_id}/pdf", headers=headers,
        ).status_code == 403)
        for endpoint in (
            "/api/payroll/companies",
            "/api/payroll/people",
            "/api/payroll/coverage",
            "/api/payroll/templates",
        ):
            check(f"{role_user.role} cannot access management API {endpoint}", client.get(
                endpoint, headers=headers,
            ).status_code == 403)
    check("Finance can access management company selection", client.get(
        "/api/payroll/companies", headers=finance_headers,
    ).status_code == 200)
    check("Operations can access management company selection", client.get(
        "/api/payroll/companies", headers=operations_headers,
    ).status_code == 200)
    check("Operations can see a draft payslip", client.get(
        "/api/payroll/payslips", headers=operations_headers,
    ).get_json()[0]["id"] == payslip_id)
    check("Operations can access salary-template management", client.get(
        "/api/payroll/templates", headers=operations_headers,
    ).status_code == 200)

    edit_payload = {
        **initial,
        "earnings": [
            {"name": "Basic Salary", "amount": 1200},
            {"name": "Custom Project Bonus", "amount": 500},
        ],
        "deductions": [{"name": "Custom Deduction", "amount": 125}],
    }
    operations_edit = client.put(
        f"/api/payroll/payslips/{payslip_id}",
        headers=operations_headers,
        json=edit_payload,
    )
    check("Operations can edit a draft payslip", operations_edit.status_code == 200)
    response = client.put(f"/api/payroll/payslips/{payslip_id}", headers=finance_headers, json=edit_payload)
    check("Finance edits a draft payslip", response.status_code == 200 and response.get_json()["net_pay"] == 1575)
    lop_edit = client.put(
        f"/api/payroll/payslips/{payslip_id}",
        headers=finance_headers,
        json={
            **edit_payload,
            "lop_days": 2,
            "deductions": [
                {"name": "Custom Deduction", "amount": 125},
                {"name": "Absent", "amount": 56.67},
            ],
        },
    )
    lop_updated = lop_edit.get_json()
    lop_deductions = {row["name"]: row["amount"] for row in lop_updated["deductions"]}
    check(
        "editing LOP recalculates the absent deduction and paid days",
        lop_edit.status_code == 200
        and lop_updated["lop_days"] == 2
        and lop_updated["total_paid_days"] == 28
        and abs(lop_deductions["Absent"] - 113.33) < 0.001
        and abs(lop_updated["net_pay"] - 1461.67) < 0.001,
    )
    check("Manager cannot submit fields beyond LOP days", client.put(
        f"/api/payroll/manager/payslips/{payslip_id}/lop",
        headers=manager_headers,
        json={"lop_days": 3, "net_pay": 0},
    ).status_code == 400)
    manager_lop_edit = client.put(
        f"/api/payroll/manager/payslips/{payslip_id}/lop",
        headers=manager_headers,
        json={"lop_days": 3},
    )
    manager_lop_updated = manager_lop_edit.get_json()
    manager_lop_deductions = {
        row["name"]: row["amount"] for row in manager_lop_updated["deductions"]
    }
    check(
        "Manager LOP edit recalculates deduction and paid days",
        manager_lop_edit.status_code == 200
        and manager_lop_updated["lop_days"] == 3
        and manager_lop_updated["total_paid_days"] == 27
        and abs(manager_lop_deductions["Absent"] - 170) < 0.001
        and abs(manager_lop_updated["net_pay"] - 1405) < 0.001,
    )

    uploaded_bytes = b"%PDF-1.4\n% Existing signed payslip\n%%EOF\n"
    response = client.post(
        f"/api/payroll/payslips/{payslip_id}/upload",
        headers=finance_headers,
        data={"file": (io.BytesIO(uploaded_bytes), "existing-payslip.pdf")},
        content_type="multipart/form-data",
    )
    check("Finance uploads a PDF", response.status_code == 200 and response.get_json()["pdf_is_uploaded"])
    uploaded = response.get_json()
    check("Manager cannot edit a payslip with an uploaded PDF", client.put(
        f"/api/payroll/manager/payslips/{payslip_id}/lop",
        headers=manager_headers,
        json={"lop_days": 2},
    ).status_code == 409)
    upload_path = os.path.join(TestConfig.PAYSLIP_FOLDER, uploaded["pdf_path"])
    check("uploaded PDF is private", os.path.isfile(upload_path) and "uploads" in uploaded["pdf_path"])
    check("invalid upload extension is rejected", client.post(
        f"/api/payroll/payslips/{payslip_id}/upload",
        headers=finance_headers,
        data={"file": (io.BytesIO(b"not a pdf"), "bad.txt")},
        content_type="multipart/form-data",
    ).status_code == 400)

    response = client.post(f"/api/payroll/payslips/{payslip_id}/publish", headers=finance_headers)
    check("Finance publishes payslip", response.status_code == 200 and response.get_json()["status"] == "published")
    response = client.get(f"/api/payroll/payslips/{employee.id}", headers=employee_headers)
    employee_payslips = response.get_json()
    check(
        "employee endpoint returns year data for published payslips",
        response.status_code == 200
        and [row["id"] for row in employee_payslips] == [payslip_id]
        and employee_payslips[0]["year"] == 2026
        and employee_payslips[0]["status"] == "published",
    )
    check("employee's all-payslips endpoint is restricted to their own records", client.get(
        "/api/payroll/payslips", headers=employee_headers,
    ).get_json() == [response.get_json()[0]])
    response = client.get(f"/api/payroll/payslips/{payslip_id}/pdf", headers=employee_headers)
    check("employee downloads their published PDF", response.status_code == 200 and response.data == uploaded_bytes)
    response.close()
    check("public uploads route does not expose payslips", client.get(f"/static/uploads/{uploaded['pdf_path']}").status_code == 404)
    check("employee cannot remove an uploaded PDF", client.delete(
        f"/api/payroll/payslips/{payslip_id}/pdf", headers=employee_headers,
    ).status_code == 403)
    replacement_bytes = b"%PDF-1.4\n% Replacement payslip\n%%EOF\n"
    replacement_response = client.post(
        f"/api/payroll/payslips/{payslip_id}/upload",
        headers=finance_headers,
        data={"file": (io.BytesIO(replacement_bytes), "replacement-payslip.pdf")},
        content_type="multipart/form-data",
    )
    replacement = replacement_response.get_json()
    check("Finance can replace an existing uploaded PDF", replacement_response.status_code == 200 and replacement["pdf_is_uploaded"] and replacement["pdf_filename"] == "replacement-payslip.pdf")
    check("replaced uploaded PDF is removed from private storage", not os.path.exists(upload_path))
    replacement_path = os.path.join(TestConfig.PAYSLIP_FOLDER, replacement["pdf_path"])
    remove_response = client.delete(f"/api/payroll/payslips/{payslip_id}/pdf", headers=finance_headers)
    removed = remove_response.get_json()
    check("Finance can remove an uploaded PDF", remove_response.status_code == 200 and not removed["pdf_is_uploaded"])
    check("removing uploaded PDF restores the generated payslip", removed["pdf_path"] != replacement["pdf_path"] and os.path.isfile(os.path.join(TestConfig.PAYSLIP_FOLDER, removed["pdf_path"])))
    check("removed uploaded PDF is deleted from private storage", not os.path.exists(replacement_path))
    generated_download = client.get(
        f"/api/payroll/payslips/{payslip_id}/pdf", headers=employee_headers,
    )
    check("employee downloads generated PDF after uploaded PDF removal", generated_download.status_code == 200)
    generated_download.close()
    check("employee cannot edit their published payslip", client.put(
        f"/api/payroll/payslips/{payslip_id}", headers=employee_headers, json=edit_payload,
    ).status_code == 403)
    check("employee cannot create payslips", client.post(
        "/api/payroll/payslips", headers=employee_headers, json=initial,
    ).status_code == 403)
    check("employee cannot publish payslips", client.post(
        f"/api/payroll/payslips/{payslip_id}/publish", headers=employee_headers,
    ).status_code == 403)
    check("employee cannot upload a payslip", client.post(
        f"/api/payroll/payslips/{payslip_id}/upload",
        headers=employee_headers,
        data={"file": (io.BytesIO(uploaded_bytes), "blocked.pdf")},
        content_type="multipart/form-data",
    ).status_code == 403)
    check("employee cannot delete a payslip", client.delete(
        f"/api/payroll/payslips/{payslip_id}", headers=employee_headers,
    ).status_code == 403)

    updated_payload = {
        **edit_payload,
        "company_name": "Acknowledger First Pvt Ltd",
        "month": 6,
        "year": 2026,
        "deductions": [{"name": "Custom Deduction", "amount": 2000}],
    }
    response = client.put(
        f"/api/payroll/payslips/{payslip_id}",
        headers=finance_headers,
        json=updated_payload,
    )
    check("deductions exceeding earnings are rejected", response.status_code == 400)
    check("rejected edits do not change the employee company", employee.company_name == "Acknowledger First Pvt Ltd")

    updated_payload["deductions"] = [{"name": "Custom Deduction", "amount": 125}]
    updated_payload["company_name"] = "Ana Meta IoT"
    response = client.put(
        f"/api/payroll/payslips/{payslip_id}",
        headers=finance_headers,
        json=updated_payload,
    )
    check("payslip edits reject a company/template change", response.status_code == 400)
    updated_payload["company_name"] = "Acknowledger First Pvt Ltd"
    response = client.put(
        f"/api/payroll/payslips/{payslip_id}",
        headers=finance_headers,
        json=updated_payload,
    )
    updated = response.get_json()
    check("editing a published payslip is audited as updated", response.status_code == 200 and updated["status"] == "updated")
    check("updated payslip retains publication and update audit fields", updated["published_by"] == finance.id and updated["updated_by"] == finance.id)
    check("employee can still view an updated published payslip", len(client.get(
        f"/api/payroll/payslips/{employee.id}", headers=employee_headers,
    ).get_json()) == 1)
    check("Operations can view a published payslip", client.get(
        f"/api/payroll/payslip/{payslip_id}", headers=operations_headers,
    ).status_code == 200)

    for role_user, headers in zip(readonly_users, readonly_headers):
        if role_user.role == CONTRACT_EMPLOYEE:
            check("contract employee cannot list another employee's published payslip", client.get(
                "/api/payroll/payslips", headers=headers,
            ).status_code == 200 and client.get(
                "/api/payroll/payslips", headers=headers,
            ).get_json() == [])
            check("contract employee cannot view another employee's published payslip", client.get(
                f"/api/payroll/payslip/{payslip_id}", headers=headers,
            ).status_code == 403)
            check("contract employee cannot download another employee's published payslip", client.get(
                f"/api/payroll/payslips/{payslip_id}/pdf", headers=headers,
            ).status_code == 403)
        else:
            response = client.get("/api/payroll/payslips", headers=headers)
            check(f"{role_user.role} can view published payslips", response.status_code == 200 and len(response.get_json()) == 1)
            check(f"{role_user.role} can view a published payslip directly", client.get(
                f"/api/payroll/payslip/{payslip_id}", headers=headers,
            ).status_code == 200)
            check(f"{role_user.role} can download a published payslip", client.get(
                f"/api/payroll/payslips/{payslip_id}/pdf", headers=headers,
            ).status_code == 200)
        check(f"{role_user.role} cannot create payslips", client.post(
            "/api/payroll/payslips", headers=headers, json=initial,
        ).status_code == 403)
        check(f"{role_user.role} cannot edit through the API", client.put(
            f"/api/payroll/payslips/{payslip_id}", headers=headers, json=edit_payload,
        ).status_code == 403)
        check(f"{role_user.role} cannot publish through the API", client.post(
            f"/api/payroll/payslips/{payslip_id}/publish", headers=headers,
        ).status_code == 403)
        check(f"{role_user.role} cannot upload through the API", client.post(
            f"/api/payroll/payslips/{payslip_id}/upload",
            headers=headers,
            data={"file": (io.BytesIO(uploaded_bytes), "blocked.pdf")},
            content_type="multipart/form-data",
        ).status_code == 403)
        check(f"{role_user.role} cannot delete through the API", client.delete(
            f"/api/payroll/payslips/{payslip_id}", headers=headers,
        ).status_code == 403)
        check(f"{role_user.role} cannot mark payslips paid through the API", client.post(
            f"/api/payroll/payslips/{payslip_id}/mark-paid", headers=headers,
        ).status_code == 403)

    for company_name, month, layout_key in (
        ("Ana Meta IoT", 7, "ana_meta_iot"),
        ("Acknowledger First Pvt Ltd", 8, "acknowledger_first"),
        ("Vkalpa Innovations", 9, "vkalpa_innovations"),
    ):
        response = client.patch(
            f"/api/payroll/people/{other_employee.id}/company",
            headers=finance_headers,
            json={"company_name": company_name},
        )
        check(f"Finance assigns {company_name}", response.status_code == 200)
        payload = {
            **initial,
            "user_id": other_employee.id,
            "month": month,
            "company_name": company_name,
        }
        response = client.post("/api/payroll/payslips", headers=finance_headers, json=payload)
        generated_payslip = response.get_json()
        check(f"{company_name} template creates a payslip", response.status_code == 201
              and generated_payslip["company_name"] == company_name
              and generated_payslip["template_snapshot"]["layout_key"] == layout_key)
        generated = os.path.join(TestConfig.PAYSLIP_FOLDER, generated_payslip["pdf_path"])
        check(f"{company_name} PDF exists", os.path.isfile(generated))
        with pdfplumber.open(generated) as document:
            page = document.pages[0]
            page_text = page.extract_text() or ""
            if company_name == "Vkalpa Innovations":
                header_matches = (
                    len(page.images) == 1
                    and "FOR THE MONTH OF SEPTEMBER" in page_text
                    and "01 Sep 2026 - 30 Sep 2026" in page_text
                )
            else:
                header_tokens = {
                    "Ana Meta IoT": ("PAYSLIP",),
                    "Acknowledger First Pvt Ltd": ("Acknowledger First Pvt Ltd",),
                }[company_name]
                header_matches = all(token in page_text for token in header_tokens)
                if company_name == "Ana Meta IoT":
                    header_matches = header_matches and bool(page.images)
            check(f"{company_name} PDF uses the assigned company header", header_matches)
        if month == 7:
            foreign_payslip_id = response.get_json()["id"]
            check("Manager cannot edit a non-report's payslip", client.put(
                f"/api/payroll/manager/payslips/{foreign_payslip_id}/lop",
                headers=manager_headers,
                json={"lop_days": 2},
            ).status_code == 403)
            check("Finance publishes another employee's payslip", client.post(
                f"/api/payroll/payslips/{foreign_payslip_id}/publish",
                headers=finance_headers,
            ).status_code == 200)
            employee_rows = client.get("/api/payroll/payslips", headers=employee_headers).get_json()
            check("employee's all-payslips endpoint excludes other employees", all(
                row["user_id"] == employee.id for row in employee_rows
            ))
            check("employee cannot fetch another employee's published payslip", client.get(
                f"/api/payroll/payslip/{foreign_payslip_id}", headers=employee_headers,
            ).status_code == 403)
            check("employee cannot download another employee's published PDF", client.get(
                f"/api/payroll/payslips/{foreign_payslip_id}/pdf", headers=employee_headers,
            ).status_code == 403)

    delete_draft_payload = {
        **initial,
        "user_id": other_employee.id,
        "month": 10,
        "company_name": other_employee.company_name,
    }
    delete_draft_response = client.post(
        "/api/payroll/payslips", headers=finance_headers, json=delete_draft_payload,
    )
    delete_draft_id = delete_draft_response.get_json()["id"]
    check("Finance deletes a draft payslip", client.delete(
        f"/api/payroll/payslips/{delete_draft_id}", headers=finance_headers,
    ).status_code == 200)

    delete_processed_payload = {
        **initial,
        "user_id": other_employee.id,
        "month": 1,
        "company_name": other_employee.company_name,
    }
    delete_processed_response = client.post(
        "/api/payroll/payslips", headers=finance_headers, json=delete_processed_payload,
    )
    check("Finance creates a processed-payslip deletion test record", delete_processed_response.status_code == 201,
          delete_processed_response.get_json())
    delete_processed_id = delete_processed_response.get_json()["id"]
    db.session.get(Payslip, delete_processed_id).status = "processed"
    db.session.commit()
    check("Finance deletes an unpublished processed payslip", client.delete(
        f"/api/payroll/payslips/{delete_processed_id}", headers=finance_headers,
    ).status_code == 200)

    check("employee cannot assign a company", client.patch(
        f"/api/payroll/people/{employee.id}/company",
        headers=employee_headers,
        json={"company_name": "Ana Meta IoT"},
    ).status_code == 403)
    check("non-Finance cannot create a payslip", client.post(
        "/api/payroll/payslips", headers=employee_headers, json=initial,
    ).status_code == 403)
    check("Finance cannot delete an updated published payslip", client.delete(
        f"/api/payroll/payslips/{payslip_id}", headers=finance_headers,
    ).status_code == 409)

print("COMPANY PAYSLIP MANAGEMENT CHECKS PASSED")
