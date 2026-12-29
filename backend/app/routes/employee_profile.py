import io
import os
import re
import uuid
import warnings
from datetime import date, datetime

from flask import Blueprint, current_app, jsonify, request, send_from_directory
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import EmployeeEmergencyCommunication, EmployeeFamilyMember, User
from app.roles import EMPLOYEE, HR_OPERATIONS, MANAGER, SUPER_ADMIN
from app.utils.security import roles_required

bp = Blueprint("employee_profile", __name__, url_prefix="/api")

PROFILE_FIELDS = {
    "full_name": (150, False),
    "email": (150, False),
    "phone": (20, True),
    "date_of_birth": (None, True),
    "gender": (30, True),
    "blood_group": (10, True),
    "marital_status": (30, True),
    "residential_address": (2000, True),
    "permanent_address": (2000, True),
    "emergency_contact_name": (150, True),
    "emergency_contact_relationship": (100, True),
    "emergency_contact_phone": (30, True),
    "location": (120, True),
    "pan": (10, True),
    "bank_account_name": (150, True),
    "bank_account_number": (40, True),
    "ifsc_code": (11, True),
}
FAMILY_FIELDS = {
    "name": (150, False),
    "relationship": (100, False),
    "date_of_birth": (None, True),
    "phone": (None, False),
    "is_emergency_contact": (None, True),
    "notes": (500, True),
}
COMMUNICATION_METHODS = {"phone", "sms", "email", "other"}
MARITAL_STATUSES = {"Single", "Married", "Separated", "Divorced", "Widowed"}
PROFILE_PHOTO_FORMATS = {
    ".png": ("PNG", {"image/png"}),
    ".jpg": ("JPEG", {"image/jpeg", "image/jpg"}),
    ".jpeg": ("JPEG", {"image/jpeg", "image/jpg"}),
    ".webp": ("WEBP", {"image/webp"}),
}
PROFILE_PHOTO_URL = re.compile(r"^/employees/(\d+)/profile-photo/([a-f0-9]{32})$")


def _json_object():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return None
    return payload


def _text(value, field, max_length, optional=False):
    if value is None and optional:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text.")
    value = value.strip()
    if not value and optional:
        return None
    if not value:
        raise ValueError(f"{field} is required.")
    if max_length and len(value) > max_length:
        raise ValueError(f"{field} must be {max_length} characters or fewer.")
    return value


def _date(value, field, optional=True):
    if value in (None, "") and optional:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} must use YYYY-MM-DD format.")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} must use YYYY-MM-DD format.") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{field} must use YYYY-MM-DD format.")
    if parsed > date.today():
        raise ValueError(f"{field} cannot be in the future.")
    return parsed


def _authorize_profile(target_user_id):
    actor_id = int(get_jwt_identity())
    role = get_jwt().get("role")
    if target_user_id == actor_id:
        return None
    target = db.session.get(User, target_user_id)
    if target is None:
        return jsonify({"message": "Employee not found."}), 404
    if role in (HR_OPERATIONS, SUPER_ADMIN):
        return None
    if role == MANAGER and target.manager_id == actor_id:
        return None
    return jsonify({"message": "You do not have permission to access this employee profile."}), 403


def _authorize_hr_record(employee_id, allow_self=False):
    employee = User.query.get_or_404(employee_id)
    actor_id = int(get_jwt_identity())
    role = get_jwt().get("role")
    if allow_self and employee.id == actor_id:
        return employee, None
    if role in (HR_OPERATIONS, SUPER_ADMIN):
        return employee, None
    if (
        role == MANAGER
        and employee.id != actor_id
        and employee.manager_id == actor_id
        and employee.role != SUPER_ADMIN
    ):
        return employee, None
    return None, (jsonify({"message": "You can only access HR records for your own direct reports."}), 403)


def _validate_profile(payload):
    unknown = set(payload) - set(PROFILE_FIELDS)
    if unknown:
        protected = ", ".join(sorted(unknown))
        raise ValueError(f"These fields cannot be edited from My Profile: {protected}.")

    values = {}
    for field, (limit, optional) in PROFILE_FIELDS.items():
        if field not in payload:
            continue
        if field == "date_of_birth":
            values[field] = _date(payload[field], "Date of birth")
        elif field == "marital_status":
            value = _text(payload[field], "Marital status", limit, optional)
            if value and value not in MARITAL_STATUSES:
                raise ValueError("Choose a valid marital status.")
            values[field] = value
        elif field == "ifsc_code":
            value = _text(payload[field], "IFSC code", limit, optional)
            value = value.upper() if value else value
            if value and not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", value):
                raise ValueError("Enter a valid 11-character IFSC code.")
            values[field] = value
        else:
            value = _text(payload[field], field.replace("_", " ").title(), limit, optional)
            if field == "email" and value and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
                raise ValueError("Enter a valid email address.")
            if field == "phone" and value and not re.fullmatch(r"[+0-9().\-\s]{5,20}", value):
                raise ValueError("Enter a valid phone number.")
            if field == "emergency_contact_phone" and value and not re.fullmatch(r"[+0-9().\-\s]{5,30}", value):
                raise ValueError("Enter a valid emergency contact phone number.")
            if field == "pan" and value:
                value = value.upper()
                if not re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", value):
                    raise ValueError("Enter a valid 10-character PAN.")
            values[field] = value.lower() if field == "email" and value else value
    return values


def _deny_self_name_edit(user, payload):
    actor_id = int(get_jwt_identity())
    role = get_jwt().get("role")
    if (
        "full_name" in payload
        and user.id == actor_id
        and role not in (HR_OPERATIONS, SUPER_ADMIN)
    ):
        return jsonify({"message": "Your name is managed by HR and cannot be changed from My Profile."}), 403
    return None


def _remove_profile_photo(user_id, avatar_url):
    match = PROFILE_PHOTO_URL.fullmatch(avatar_url or "")
    if not match or int(match.group(1)) != user_id:
        return
    path = os.path.join(
        current_app.config["PROFILE_PHOTO_FOLDER"],
        str(user_id),
        f"{match.group(2)}.webp",
    )
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except OSError:
        current_app.logger.exception("Could not remove the replaced profile photo.")


@bp.get("/profile/me")
@jwt_required()
def get_my_profile():
    user = User.query.get_or_404(int(get_jwt_identity()))
    return jsonify(user.personal_profile_dict())


@bp.patch("/profile/me")
@jwt_required()
def update_my_profile():
    user = User.query.get_or_404(int(get_jwt_identity()))
    payload = _json_object()
    if payload is None:
        return jsonify({"message": "Profile data must be a JSON object."}), 400
    denied = _deny_self_name_edit(user, payload)
    if denied:
        return denied
    try:
        values = _validate_profile(payload)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    if "email" in values:
        duplicate = User.query.filter(
            User.email == values["email"], User.id != user.id
        ).first()
        if duplicate:
            return jsonify({"message": "Email already in use."}), 409
    for field, value in values.items():
        setattr(user, field, value)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"message": "Email already in use."}), 409
    return jsonify({
        "message": "Profile updated successfully.",
        "profile": user.personal_profile_dict(),
        "user": user.to_dict(),
    })


@bp.post("/profile/me/photo")
@jwt_required()
def upload_my_profile_photo():
    user = User.query.get_or_404(int(get_jwt_identity()))
    upload = request.files.get("photo")
    if upload is None or not upload.filename:
        return jsonify({"message": "Choose a profile photo to upload."}), 400

    extension = os.path.splitext(secure_filename(upload.filename))[1].lower()
    expected_format = PROFILE_PHOTO_FORMATS.get(extension)
    if not expected_format:
        return jsonify({"message": "Choose a PNG, JPG, JPEG, or WEBP image."}), 400
    expected_image_format, expected_mime_types = expected_format
    mime_type = (upload.mimetype or "").lower()
    if mime_type and mime_type not in expected_mime_types:
        return jsonify({"message": "The selected file type does not match its extension."}), 400

    limit = current_app.config["MAX_PROFILE_PHOTO_BYTES"]
    content = upload.stream.read(limit + 1)
    if not content:
        return jsonify({"message": "The selected image is empty."}), 400
    if len(content) > limit:
        return jsonify({"message": f"Profile photos must be {limit // (1024 * 1024)} MB or smaller."}), 400

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content)) as image:
                if image.format != expected_image_format:
                    return jsonify({"message": "The image content does not match its file type."}), 400
                if image.width * image.height > 25_000_000 or getattr(image, "n_frames", 1) != 1:
                    return jsonify({"message": "Choose a still image with no more than 25 megapixels."}), 400
                image.verify()
            with Image.open(io.BytesIO(content)) as image:
                image = ImageOps.exif_transpose(image)
                image.thumbnail((1200, 1200))
                has_alpha = image.mode in ("RGBA", "LA") or "transparency" in image.info
                normalized = image.convert("RGBA" if has_alpha else "RGB")
                output = io.BytesIO()
                normalized.save(output, format="WEBP", quality=85, method=6)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning, ValueError):
        return jsonify({"message": "Upload a valid PNG, JPG, JPEG, or WEBP image."}), 400

    photo_id = uuid.uuid4().hex
    photo_path = os.path.join(
        current_app.config["PROFILE_PHOTO_FOLDER"],
        str(user.id),
        f"{photo_id}.webp",
    )
    try:
        os.makedirs(os.path.dirname(photo_path), exist_ok=True)
        with open(photo_path, "xb") as stored:
            stored.write(output.getvalue())
    except OSError:
        current_app.logger.exception("Could not store the uploaded profile photo.")
        return jsonify({"message": "Could not save your profile photo."}), 500

    old_avatar_url = user.avatar_url
    user.avatar_url = f"/employees/{user.id}/profile-photo/{photo_id}"
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        try:
            os.remove(photo_path)
        except OSError:
            current_app.logger.exception("Could not remove a profile photo after the database update failed.")
        current_app.logger.exception("Could not update the employee profile photo.")
        return jsonify({"message": "Could not update your profile photo."}), 500

    _remove_profile_photo(user.id, old_avatar_url)
    return jsonify({"message": "Profile photo updated successfully.", "user": user.to_dict()})


@bp.get("/employees/<int:employee_id>/profile-photo/<photo_id>")
@jwt_required()
def get_employee_profile_photo(employee_id, photo_id):
    user = User.query.get_or_404(employee_id)
    denied = _authorize_profile(user.id)
    if denied:
        return denied
    if not re.fullmatch(r"[a-f0-9]{32}", photo_id):
        return jsonify({"message": "Profile photo not found."}), 404
    if user.avatar_url != f"/employees/{user.id}/profile-photo/{photo_id}":
        return jsonify({"message": "Profile photo not found."}), 404

    storage_key = f"{user.id}/{photo_id}.webp"
    response = send_from_directory(
        current_app.config["PROFILE_PHOTO_FOLDER"],
        storage_key,
        mimetype="image/webp",
        conditional=False,
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@bp.get("/employees/<int:employee_id>/profile")
@jwt_required()
def get_employee_profile(employee_id):
    user = User.query.get_or_404(employee_id)
    denied = _authorize_profile(user.id)
    if denied:
        return denied
    return jsonify(user.personal_profile_dict())


@bp.patch("/employees/<int:employee_id>/profile")
@jwt_required()
def update_employee_profile(employee_id):
    user = User.query.get_or_404(employee_id)
    denied = _authorize_profile(user.id)
    if denied:
        return denied
    payload = _json_object()
    if payload is None:
        return jsonify({"message": "Profile data must be a JSON object."}), 400
    denied = _deny_self_name_edit(user, payload)
    if denied:
        return denied
    try:
        values = _validate_profile(payload)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    if "email" in values:
        duplicate = User.query.filter(
            User.email == values["email"], User.id != user.id
        ).first()
        if duplicate:
            return jsonify({"message": "Email already in use."}), 409
    for field, value in values.items():
        setattr(user, field, value)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"message": "Email already in use."}), 409
    return jsonify({
        "message": "Profile updated successfully.",
        "profile": user.personal_profile_dict(),
        "user": user.to_dict(),
    })


def _family_payload(payload, partial=False):
    unknown = set(payload) - set(FAMILY_FIELDS)
    if unknown:
        raise ValueError(f"Unsupported family-member field(s): {', '.join(sorted(unknown))}.")
    values = {}
    for field, (limit, optional) in FAMILY_FIELDS.items():
        if field == "phone":
            if field not in payload:
                if not partial:
                    raise ValueError("Phone number must contain exactly 10 digits (0-9).")
                continue
            phone = payload[field]
            if not isinstance(phone, str) or not re.fullmatch(r"[0-9]{10}", phone):
                raise ValueError("Phone number must contain exactly 10 digits (0-9).")
            values[field] = phone
            continue
        if field not in payload:
            if not partial and not optional:
                raise ValueError(f"{field.replace('_', ' ').title()} is required.")
            continue
        if field == "date_of_birth":
            values[field] = _date(payload[field], "Date of birth")
        elif field == "is_emergency_contact":
            if not isinstance(payload[field], bool):
                raise ValueError("is_emergency_contact must be true or false.")
            values[field] = payload[field]
        else:
            values[field] = _text(payload[field], field.replace("_", " ").title(), limit, optional)
    return values


@bp.get("/profile/family")
@jwt_required()
def list_family_members():
    target_user_id = request.args.get("user_id", type=int) or int(get_jwt_identity())
    denied = _authorize_profile(target_user_id)
    if denied:
        return denied
    rows = EmployeeFamilyMember.query.filter_by(user_id=target_user_id).order_by(
        EmployeeFamilyMember.name.asc(), EmployeeFamilyMember.id.asc()
    ).all()
    return jsonify([row.to_dict() for row in rows])


@bp.post("/profile/family")
@jwt_required()
def create_family_member():
    payload = _json_object()
    if payload is None:
        return jsonify({"message": "Family-member data must be a JSON object."}), 400
    target_user_id = request.args.get("user_id", type=int) or int(get_jwt_identity())
    denied = _authorize_profile(target_user_id)
    if denied:
        return denied
    try:
        values = _family_payload(payload)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    member = EmployeeFamilyMember(user_id=target_user_id, **values)
    db.session.add(member)
    db.session.commit()
    return jsonify(member.to_dict()), 201


@bp.put("/profile/family/<int:member_id>")
@jwt_required()
def update_family_member(member_id):
    member = EmployeeFamilyMember.query.get_or_404(member_id)
    denied = _authorize_profile(member.user_id)
    if denied:
        return denied
    payload = _json_object()
    if payload is None:
        return jsonify({"message": "Family-member data must be a JSON object."}), 400
    try:
        values = _family_payload(payload, partial=True)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    for field, value in values.items():
        setattr(member, field, value)
    db.session.commit()
    return jsonify(member.to_dict())


@bp.delete("/profile/family/<int:member_id>")
@jwt_required()
def delete_family_member(member_id):
    member = EmployeeFamilyMember.query.get_or_404(member_id)
    denied = _authorize_profile(member.user_id)
    if denied:
        return denied
    db.session.delete(member)
    db.session.commit()
    return jsonify({"message": "Family member removed."})


@bp.get("/employees/<int:employee_id>/statutory")
@roles_required(HR_OPERATIONS, SUPER_ADMIN, MANAGER, EMPLOYEE)
def get_employee_statutory(employee_id):
    employee, denied = _authorize_hr_record(employee_id, allow_self=True)
    if denied:
        return denied
    return jsonify({"user_id": employee.id, "uan": employee.uan})


@bp.put("/employees/<int:employee_id>/statutory")
@roles_required(HR_OPERATIONS, SUPER_ADMIN, MANAGER)
def update_employee_statutory(employee_id):
    employee, denied = _authorize_hr_record(employee_id)
    if denied:
        return denied
    payload = _json_object()
    if payload is None or set(payload) != {"uan"}:
        return jsonify({"message": "Provide only the uan field."}), 400
    uan = payload["uan"]
    if uan in (None, ""):
        employee.uan = None
    elif not isinstance(uan, str) or not re.fullmatch(r"\d{12}", uan.strip()):
        return jsonify({"message": "UAN must contain exactly 12 digits."}), 400
    else:
        employee.uan = uan.strip()
    db.session.commit()
    return jsonify({"user_id": employee.id, "uan": employee.uan})


@bp.get("/employees/<int:employee_id>/emergency-communications")
@roles_required(HR_OPERATIONS, SUPER_ADMIN, MANAGER)
def list_emergency_communications(employee_id):
    _, denied = _authorize_hr_record(employee_id)
    if denied:
        return denied
    rows = EmployeeEmergencyCommunication.query.filter_by(employee_id=employee_id).order_by(
        EmployeeEmergencyCommunication.contacted_at.desc(),
        EmployeeEmergencyCommunication.id.desc(),
    ).all()
    return jsonify([row.to_dict() for row in rows])


@bp.post("/employees/<int:employee_id>/emergency-communications")
@roles_required(HR_OPERATIONS, SUPER_ADMIN, MANAGER)
def record_emergency_communication(employee_id):
    employee, denied = _authorize_hr_record(employee_id)
    if denied:
        return denied
    payload = _json_object()
    required = {"contact_name", "communication_method", "purpose"}
    allowed = required | {
        "family_member_id", "relationship", "contact_phone", "notes", "outcome",
        "contacted_at",
    }
    if payload is None:
        return jsonify({"message": "Communication data must be a JSON object."}), 400
    if set(payload) - allowed or not required.issubset(payload):
        return jsonify({"message": "Provide contact_name, communication_method, and purpose; unsupported fields are not allowed."}), 400
    try:
        contact_name = _text(payload["contact_name"], "Contact name", 150)
        purpose = _text(payload["purpose"], "Purpose", 255)
        method = _text(payload["communication_method"], "Communication method", 30)
        if method not in COMMUNICATION_METHODS:
            raise ValueError("Communication method must be phone, sms, email, or other.")
        relationship = _text(payload.get("relationship"), "Relationship", 100, True)
        contact_phone = _text(payload.get("contact_phone"), "Contact phone", 30, True)
        notes = _text(payload.get("notes"), "Notes", 1000, True)
        outcome = _text(payload.get("outcome"), "Outcome", 255, True)
        contacted_at = datetime.fromisoformat(payload["contacted_at"]) if payload.get("contacted_at") else datetime.utcnow()
        family_member_id = payload.get("family_member_id")
        if family_member_id is not None:
            family = EmployeeFamilyMember.query.filter_by(
                id=family_member_id, user_id=employee_id
            ).first()
            if family is None:
                raise ValueError("The selected family member does not belong to this employee.")
    except (ValueError, TypeError) as exc:
        return jsonify({"message": str(exc)}), 400
    communication = EmployeeEmergencyCommunication(
        employee_id=employee_id,
        family_member_id=family_member_id,
        contact_name=contact_name,
        relationship=relationship,
        contact_phone=contact_phone,
        communication_method=method,
        purpose=purpose,
        notes=notes,
        outcome=outcome,
        contacted_at=contacted_at,
        recorded_by=int(get_jwt_identity()),
    )
    db.session.add(communication)
    db.session.commit()
    return jsonify(communication.to_dict()), 201
