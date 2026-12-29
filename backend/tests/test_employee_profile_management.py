import io
import os
import sys
import tempfile
from datetime import date, datetime, timedelta

sys.path.insert(0, ".")

from config import Config


_document_dir = tempfile.TemporaryDirectory(prefix="hrms-employee-documents-")
_profile_photo_dir = tempfile.TemporaryDirectory(prefix="hrms-profile-photos-")


class TestConfig(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    EMPLOYEE_DOCUMENT_FOLDER = _document_dir.name
    PROFILE_PHOTO_FOLDER = _profile_photo_dir.name


from app import create_app
from app.extensions import db
from app.models import Attendance, EmployeeDocument, EmployeeFamilyMember, User
from app.roles import EMPLOYEE, HR_OPERATIONS, MANAGER
from PIL import Image


app = create_app(TestConfig)


def check(label, condition, details=""):
    print(f"[{'PASS' if condition else 'FAIL'}] {label} {details}")
    if not condition:
        raise SystemExit(f"Stopped at: {label}")


with app.app_context():
    db.create_all()
    manager = User(employee_code="MGR-1", full_name="Manager", email="manager@test.local", role=MANAGER)
    hr = User(employee_code="HR-1", full_name="HR", email="hr@test.local", role=HR_OPERATIONS)
    employee = User(
        employee_code="EMP-1",
        full_name="Employee",
        email="employee@test.local",
        role=EMPLOYEE,
        manager=manager,
    )
    outsider = User(employee_code="EMP-2", full_name="Outsider", email="outsider@test.local", role=EMPLOYEE)
    for user in (manager, hr, employee, outsider):
        user.set_password("test-password")
        db.session.add(user)
    db.session.commit()

    client = app.test_client()

    def login(email):
        response = client.post("/api/auth/login", json={"email": email, "password": "test-password"})
        check(f"login {email}", response.status_code == 200)
        return {"Authorization": f"Bearer {response.get_json()['access_token']}"}

    employee_headers = login(employee.email)
    manager_headers = login(manager.email)
    hr_headers = login(hr.email)
    outsider_headers = login(outsider.email)

    response = client.post(
        "/api/profile/me/photo",
        data={"photo": (io.BytesIO(b"anything"), "profile.png")},
        content_type="multipart/form-data",
    )
    check("unauthenticated user cannot upload profile photo", response.status_code == 401)

    photo_buffer = io.BytesIO()
    Image.new("RGB", (4, 3), (255, 0, 0)).save(photo_buffer, format="PNG")
    photo_buffer.seek(0)
    response = client.post(
        "/api/profile/me/photo",
        headers=employee_headers,
        data={"photo": (photo_buffer, "profile.png")},
        content_type="multipart/form-data",
    )
    check("employee uploads own profile photo", response.status_code == 200)
    photo_url = response.get_json()["user"]["avatar_url"]
    photo_id = photo_url.rsplit("/", 1)[-1]
    photo_path = os.path.join(TestConfig.PROFILE_PHOTO_FOLDER, str(employee.id), f"{photo_id}.webp")
    check("profile photo is saved in private storage", os.path.isfile(photo_path))
    response = client.get(f"/api{photo_url}", headers=employee_headers)
    check(
        "employee can retrieve own protected photo",
        response.status_code == 200
        and response.mimetype == "image/webp"
        and response.headers.get("Cache-Control") == "private, no-store",
        f"url={photo_url}, status={response.status_code}, mime={response.mimetype}, body={response.get_json(silent=True)}",
    )
    response = client.get(f"/api{photo_url}", headers=manager_headers)
    check("direct manager can retrieve report photo", response.status_code == 200)
    response = client.get(f"/api{photo_url}", headers=outsider_headers)
    check("unrelated employee cannot retrieve another photo", response.status_code == 403)
    response = client.post(
        "/api/profile/me/photo",
        headers=employee_headers,
        data={"photo": (io.BytesIO(b"not an image"), "invalid.png")},
        content_type="multipart/form-data",
    )
    check("profile photo rejects invalid image content", response.status_code == 400)
    response = client.post(
        "/api/profile/me/photo",
        headers=employee_headers,
        data={"photo": (io.BytesIO(b"x" * (5 * 1024 * 1024 + 1)), "large.png")},
        content_type="multipart/form-data",
    )
    check("profile photo rejects files over 5 MB", response.status_code == 400)

    replacement_buffer = io.BytesIO()
    Image.new("RGB", (5, 5), (0, 0, 255)).save(replacement_buffer, format="PNG")
    replacement_buffer.seek(0)
    response = client.post(
        "/api/profile/me/photo",
        headers=employee_headers,
        data={"photo": (replacement_buffer, "replacement.png")},
        content_type="multipart/form-data",
    )
    replacement_url = response.get_json()["user"]["avatar_url"]
    check(
        "replacing profile photo stores new photo and removes old file",
        response.status_code == 200
        and replacement_url != photo_url
        and not os.path.exists(photo_path),
    )
    response = client.get(f"/api{photo_url}", headers=employee_headers)
    check("replaced profile photo URL is no longer available", response.status_code == 404)

    response = client.patch(
        "/api/profile/me",
        headers=employee_headers,
        json={"full_name": "Self Renamed"},
    )
    check("employee cannot rename self through self profile endpoint", response.status_code == 403)

    response = client.patch(
        "/api/profile/me",
        headers=employee_headers,
        json={
            "email": "updated.employee@test.local",
            "date_of_birth": "1994-06-15",
            "blood_group": "A+",
            "marital_status": "Married",
            "residential_address": "10 Main Street",
        },
    )
    check("employee updates permitted personal fields", response.status_code == 200)
    check("employee name remains read-only in self profile", response.get_json()["user"]["full_name"] == "Employee")
    check("marital status persists in profile", response.get_json()["profile"]["marital_status"] == "Married")
    invalid_marital_response = client.patch(
        "/api/profile/me",
        headers=employee_headers,
        json={"marital_status": "Unknown"},
    )
    check("unsupported marital status is rejected", invalid_marital_response.status_code == 400)
    check("invalid marital status leaves saved value unchanged", db.session.get(User, employee.id).marital_status == "Married")
    clear_marital_response = client.patch(
        "/api/profile/me",
        headers=employee_headers,
        json={"marital_status": ""},
    )
    check(
        "empty marital status clears to not provided",
        clear_marital_response.status_code == 200
        and clear_marital_response.get_json()["profile"]["marital_status"] is None,
    )
    check("updated profile fields persisted", response.get_json()["profile"]["date_of_birth"] == "1994-06-15")
    check("blood group is optional and persists", response.get_json()["profile"]["blood_group"] == "A+")
    response = client.patch(
        "/api/profile/me",
        headers=employee_headers,
        json={"blood_group": ""},
    )
    check("empty blood group is accepted", response.status_code == 200)
    check("empty blood group clears the value", response.get_json()["profile"]["blood_group"] is None)
    response = client.patch(
        "/api/profile/me",
        headers=employee_headers,
        json={
            "location": "Bengaluru",
            "pan": "abcde1234f",
            "bank_account_name": "Employee Name",
            "bank_account_number": "001234567890",
            "ifsc_code": "hdfc0123456",
        },
    )
    check("employee can save location, PAN and bank details", response.status_code == 200)
    profile = response.get_json()["profile"]
    check("PAN is normalized and profile fields persist", profile["pan"] == "ABCDE1234F" and profile["location"] == "Bengaluru")
    check("bank account fields persist as strings", profile["bank_account_name"] == "Employee Name" and profile["bank_account_number"] == "001234567890")
    check("IFSC is normalized and persisted", profile["ifsc_code"] == "HDFC0123456")
    response = client.patch(
        "/api/profile/me",
        headers=employee_headers,
        json={"pan": "not-a-pan"},
    )
    check("invalid PAN is rejected", response.status_code == 400)
    response = client.patch(
        "/api/profile/me",
        headers=employee_headers,
        json={"ifsc_code": "HDFC1234567"},
    )
    check("invalid IFSC format is rejected", response.status_code == 400)
    check("invalid IFSC leaves saved value unchanged", db.session.get(User, employee.id).ifsc_code == "HDFC0123456")
    response = client.patch(
        "/api/profile/me",
        headers=employee_headers,
        json={"ifsc_code": ""},
    )
    check("empty IFSC can be cleared", response.status_code == 200 and response.get_json()["profile"]["ifsc_code"] is None)
    response = client.patch(
        f"/api/employees/{employee.id}/profile",
        headers=manager_headers,
        json={"phone": "+1 555 0101"},
    )
    check("direct manager can update a report's personal contact information", response.status_code == 200)
    response = client.patch(
        f"/api/employees/{employee.id}/profile",
        headers=employee_headers,
        json={"full_name": "Self Renamed"},
    )
    check("employee cannot rename self through employee profile endpoint", response.status_code == 403)
    response = client.patch(
        f"/api/employees/{employee.id}/profile",
        headers=hr_headers,
        json={"full_name": "HR Managed Name"},
    )
    check(
        "HR retains permission to manage employee name",
        response.status_code == 200 and response.get_json()["user"]["full_name"] == "HR Managed Name",
    )
    response = client.get(
        f"/api/employees/{employee.id}/profile",
        headers=outsider_headers,
    )
    check("unrelated employee cannot view personal profile fields", response.status_code == 403)

    response = client.patch(
        "/api/profile/me",
        headers=employee_headers,
        json={"employee_code": "ROOT", "role": "super_admin", "designation": "CEO"},
    )
    check("self-service rejects protected HR fields", response.status_code == 400)
    check("protected employee fields remain unchanged", db.session.get(User, employee.id).employee_code == "EMP-1")

    response = client.patch("/api/profile/me", headers=employee_headers, json={"uan": "123456789012"})
    check("self-service rejects UAN updates", response.status_code == 400)

    family_member_payload = {
        "name": "Family Member",
        "relationship": "Parent",
        "date_of_birth": "1960-01-02",
        "is_emergency_contact": True,
    }
    invalid_family_phones = (
        "",
        "987654321",
        "98765432101",
        "98765abc10",
        "98765@3210",
        "98765 3210",
        "98765.4321",
        "-987654321",
        9876543210,
    )
    for phone in invalid_family_phones:
        response = client.post(
            "/api/profile/family",
            headers=employee_headers,
            json={**family_member_payload, "phone": phone},
        )
        check(
            f"family phone rejects {phone!r}",
            response.status_code == 400
            and response.get_json()["message"] == "Phone number must contain exactly 10 digits (0-9).",
        )

    response = client.post(
        "/api/profile/family",
        headers=employee_headers,
        json=family_member_payload,
    )
    check("family phone is required", response.status_code == 400)

    response = client.post(
        "/api/profile/family",
        headers=employee_headers,
        json={**family_member_payload, "phone": "0987654321"},
    )
    check("employee adds family member", response.status_code == 201)
    family_member_id = response.get_json()["id"]
    check("family phone remains a string including its leading zero", response.get_json()["phone"] == "0987654321")
    response = client.put(
        f"/api/profile/family/{family_member_id}",
        headers=employee_headers,
        json={"phone": "9876543210"},
    )
    check("family update accepts 9876543210", response.status_code == 200 and response.get_json()["phone"] == "9876543210")
    response = client.put(
        f"/api/profile/family/{family_member_id}",
        headers=employee_headers,
        json={"phone": "98765432101"},
    )
    check("family update rejects an invalid phone", response.status_code == 400)
    response = client.put(
        f"/api/profile/family/{family_member_id}",
        headers=employee_headers,
        json={"phone": "0123456789"},
    )
    check("family update accepts a valid 10-digit string", response.status_code == 200 and response.get_json()["phone"] == "0123456789")
    response = client.put(
        f"/api/profile/family/{family_member_id}",
        headers=outsider_headers,
        json={"name": "Hijacked"},
    )
    check("other employee cannot edit family member", response.status_code == 403)
    response = client.get("/api/profile/family", headers=manager_headers, query_string={"user_id": employee.id})
    check("direct manager can view family record", response.status_code == 200 and len(response.get_json()) == 1)

    response = client.put(
        f"/api/employees/{employee.id}/statutory",
        headers=employee_headers,
        json={"uan": "123456789012"},
    )
    check("employee cannot set UAN", response.status_code == 403)
    response = client.get(f"/api/employees/{employee.id}/statutory", headers=employee_headers)
    check("employee can view their own UAN without edit access", response.status_code == 200 and response.get_json()["uan"] is None)
    response = client.put(
        f"/api/employees/{employee.id}/statutory",
        headers=hr_headers,
        json={"uan": "123456789012"},
    )
    check("HR sets valid UAN", response.status_code == 200)
    response = client.get(f"/api/employees/{employee.id}/statutory", headers=manager_headers)
    check("direct manager can view a report's UAN", response.status_code == 200)
    response = client.put(
        f"/api/employees/{employee.id}/statutory",
        headers=manager_headers,
        json={"uan": "210987654321"},
    )
    check("direct manager can update a report's UAN", response.status_code == 200)
    response = client.get(f"/api/employees/{employee.id}/statutory", headers=employee_headers)
    check("employee sees the UAN set by HR or manager", response.status_code == 200 and response.get_json()["uan"] == "210987654321")
    response = client.get(f"/api/employees/{outsider.id}/statutory", headers=manager_headers)
    check("manager cannot view unrelated employee UAN", response.status_code == 403)
    response = client.get(f"/api/employees/{manager.id}/statutory", headers=manager_headers)
    check("manager can view their own UAN", response.status_code == 200)
    response = client.put(
        f"/api/employees/{employee.id}/statutory",
        headers=hr_headers,
        json={"uan": "invalid"},
    )
    check("HR UAN validation requires 12 digits", response.status_code == 400)
    response = client.get(f"/api/employees/{employee.id}", headers=employee_headers)
    check("UAN is not exposed in general employee serialization", "uan" not in response.get_json())
    check("bank, PAN and IFSC details are not exposed in general employee serialization", not {"bank_account_name", "bank_account_number", "ifsc_code", "pan", "location"}.intersection(response.get_json()))

    pdf_content = b"%PDF-1.4\n% employee document\n"
    response = client.post(
        "/api/documents",
        headers=employee_headers,
        data={
            "doc_type": "education_10th",
            "title": "Certificate",
            "file": (io.BytesIO(pdf_content), "certificate.pdf"),
        },
        content_type="multipart/form-data",
    )
    check("employee uploads a validated private document", response.status_code == 201)
    document = response.get_json()
    check("document URL is relative to the configured API base path", document["file_path"].startswith("/documents/"))
    stored_path = os.path.join(
        TestConfig.EMPLOYEE_DOCUMENT_FOLDER,
        *db.session.get(EmployeeDocument, document["id"]).storage_key.split("/"),
    )
    check("document is stored outside public upload folder", os.path.isfile(stored_path))
    response = client.get(f"/api{document['file_path']}", headers=employee_headers)
    check("employee downloads their document", response.status_code == 200 and response.data == pdf_content)
    response = client.get(f"/api{document['file_path']}", headers=outsider_headers)
    check("unrelated employee cannot download document", response.status_code == 403)
    response = client.get(
        "/static/uploads/documents/legacy/secret.pdf",
        headers=employee_headers,
    )
    check("legacy public document path is blocked", response.status_code == 404)
    response = client.get(
        "/static/uploads/Documents/legacy/secret.pdf",
        headers=employee_headers,
    )
    check("legacy document path is blocked case-insensitively", response.status_code == 404)
    response = client.patch(
        f"/api/documents/{document['id']}/verification",
        headers=employee_headers,
        json={"status": "verified"},
    )
    check("employee cannot verify documents", response.status_code == 403)
    response = client.patch(
        f"/api/documents/{document['id']}/verification",
        headers=manager_headers,
        json={"status": "verified", "note": "Checked original"},
    )
    check("direct manager can verify a report's document", response.status_code == 200 and response.get_json()["verification_status"] == "verified")
    response = client.post(
        "/api/documents",
        headers=outsider_headers,
        data={
            "doc_type": "education_10th",
            "title": "Outsider Certificate",
            "file": (io.BytesIO(pdf_content), "outsider-certificate.pdf"),
        },
        content_type="multipart/form-data",
    )
    outsider_document_id = response.get_json()["id"]
    response = client.patch(
        f"/api/documents/{outsider_document_id}/verification",
        headers=manager_headers,
        json={"status": "verified"},
    )
    check("manager cannot verify an unrelated employee's document", response.status_code == 403)
    response = client.patch(
        f"/api/documents/{document['id']}/verification",
        headers=hr_headers,
        json={"status": "verified", "note": "Checked original"},
    )
    check("HR verifies a document", response.status_code == 200 and response.get_json()["verification_status"] == "verified")

    response = client.post(
        f"/api/employees/{employee.id}/emergency-communications",
        headers=hr_headers,
        json={
            "family_member_id": family_member_id,
            "contact_name": "Family Member",
            "communication_method": "phone",
            "purpose": "Emergency notification",
            "outcome": "Reached",
        },
    )
    check("HR records emergency communication", response.status_code == 201)
    response = client.get(
        f"/api/employees/{employee.id}/emergency-communications",
        headers=manager_headers,
    )
    check("direct manager can view a report's emergency communication history", response.status_code == 200 and len(response.get_json()) == 1)
    response = client.post(
        f"/api/employees/{employee.id}/emergency-communications",
        headers=manager_headers,
        json={
            "contact_name": "Family Member",
            "communication_method": "phone",
            "purpose": "Manager follow-up",
        },
    )
    check("direct manager can record a report's emergency communication", response.status_code == 201)
    response = client.get(
        f"/api/employees/{employee.id}/emergency-communications",
        headers=outsider_headers,
    )
    check("unrelated employee cannot view emergency communications", response.status_code == 403)
    response = client.get(
        f"/api/employees/{employee.id}/emergency-communications",
        headers=employee_headers,
    )
    check("employee cannot view emergency communication history", response.status_code == 403)

    absence_date = date.today() - timedelta(days=2)
    response = client.post(
        "/api/attendance/absence",
        headers=hr_headers,
        json={"user_id": employee.id, "work_date": absence_date.isoformat(), "reason": "Unreported absence"},
    )
    check(
        "HR records absence through attendance",
        response.status_code == 201 and response.get_json()["status"] == "absent",
        f"status={response.status_code}, body={response.get_json()}",
    )
    response = client.post(
        "/api/attendance/absence",
        headers=manager_headers,
        json={"user_id": employee.id, "work_date": absence_date.isoformat(), "reason": "Not authorized"},
    )
    check("manager cannot directly record absence", response.status_code == 403)

    punch_date = date.today() - timedelta(days=1)
    db.session.add(Attendance(
        user_id=employee.id,
        work_date=punch_date,
        clock_in=datetime.combine(punch_date, datetime.min.time()),
        status="present",
    ))
    db.session.commit()
    response = client.post(
        "/api/attendance/absence",
        headers=hr_headers,
        json={"user_id": employee.id, "work_date": punch_date.isoformat(), "reason": "Incorrect"},
    )
    check("absence update cannot overwrite existing punches", response.status_code == 409)

print("All employee profile and document checks passed.")
_document_dir.cleanup()
