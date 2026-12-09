import re
from datetime import date, datetime
from flask import Blueprint, request, jsonify, current_app
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt

from app.extensions import db
from app.models import User, Department, DeviceToken, LeaveRequest, SalaryStructure
from app.models.resignation import ResignationRequest
from app.models.leave import ensure_leave_balances
from app.utils.compensation import normalize_annual_ctc
from app.utils.companies import PAYROLL_COMPANIES
from app.utils.payslip_templates import EMPLOYEE_CATEGORIES
from app.utils.security import roles_required
from app.utils.audit import audit
from app.roles import (
    ADMIN_ROLES,
    ALL_ROLES,
    CTC_HIGHER_OFFICIAL_ROLES,
    CTC_MANAGEMENT_ROLES,
    FINANCE_ACCOUNTS,
    HR_OPERATIONS,
    HR_RECRUITER,
    MANAGER,
    OPERATIONS,
    SUPER_ADMIN,
)
from sqlalchemy.exc import SQLAlchemyError

bp = Blueprint("employees", __name__, url_prefix="/api/employees")


MAX_REMOVAL_REASON = 255
COMPENSATION_FIELDS = {"annual_ctc", "ctc", "compensation"}
EMPLOYEE_WORK_SHIFTS = frozenset({"08:00-17:00", "09:30-18:30"})
WORK_SHIFT_BUFFER_OPTIONS = frozenset({5, 10, 15})
WORK_SHIFT_PATTERN = re.compile(
    r"^(?:[01]\d|2[0-3]):[0-5]\d-(?:[01]\d|2[0-3]):[0-5]\d$"
)


def _validate_work_shift(value):
    if value in (None, ""):
        return None, None
    if not isinstance(value, str) or not WORK_SHIFT_PATTERN.fullmatch(value):
        return None, "Enter a valid shift using HH:MM-HH:MM, or select a standard shift."
    start, end = value.split("-")
    if start == end:
        return None, "Shift start and end times must be different."
    return value, None


def _validate_work_shift_buffer(value, shift, default=15):
    if shift != "08:00-17:00":
        if value not in (None, ""):
            return None, "A custom attendance buffer is only available for the 8:00 AM to 5:00 PM shift."
        return None, None
    if value in (None, ""):
        value = default
    if isinstance(value, bool) or not isinstance(value, int) or value not in WORK_SHIFT_BUFFER_OPTIONS:
        return None, "Select a 5, 10, or 15 minute attendance buffer."
    return value, None


def _active_super_admin_count(exclude_id=None):
    query = User.query.filter(User.role == SUPER_ADMIN, User.is_active.is_(True))
    if exclude_id is not None:
        query = query.filter(User.id != exclude_id)
    return query.count()


def super_admin_role_guard(user, new_role, actor_id):
    """Safety rules around the Super Admin role. Returns an error response or None.
    - nobody can take away their own Super Admin role;
    - the last active Super Admin can never be demoted;
    - at most `super_admin_max` (Admin Console setting) active Super Admins."""
    from app.utils.org_settings import get_setting
    if user.role == SUPER_ADMIN and new_role != SUPER_ADMIN:
        if user.id == actor_id:
            return jsonify({"message": "You can't remove your own Super Admin role. Ask another Super Admin."}), 400
        if _active_super_admin_count(exclude_id=user.id) == 0:
            return jsonify({"message": "This is the last active Super Admin. Make someone else Super Admin first."}), 409
    if new_role == SUPER_ADMIN and user.role != SUPER_ADMIN:
        limit = int(get_setting("super_admin_max"))
        if _active_super_admin_count() >= limit:
            return jsonify({"message": f"The organisation already has the maximum of {limit} Super Admins (Admin Console > Settings)."}), 409
    return None


def _remove_user(user, actor_id, actor_role, reason):
    """Removes (deactivates) a person, with the same safeguards wherever it's triggered.
    Returns an error response, or None on success (caller commits).

    Never a hard delete: payslips, attendance, leave, documents, placements and 40+ other
    records reference a user and must be retained for compliance."""
    if user.id == actor_id:
        return jsonify({"message": "You can't remove your own account."}), 400
    if user.role == SUPER_ADMIN and actor_role != SUPER_ADMIN:
        return jsonify({"message": "Only a Super Admin can remove a Super Admin."}), 403
    if user.role == SUPER_ADMIN and user.is_active and _active_super_admin_count(exclude_id=user.id) == 0:
        return jsonify({"message": "This is the last active Super Admin and can't be removed."}), 409
    if actor_role == MANAGER:
        if user.manager_id != actor_id:
            return jsonify({"message": "You can only remove your own direct reports."}), 403
        if user.role == HR_OPERATIONS:
            return jsonify({"message": "Only HR Operations can remove an HR Operations user."}), 403
    if not user.is_active:
        return jsonify({"message": f"{user.full_name} has already been removed."}), 400

    reason = (reason or "").strip()
    if len(reason) < 3:
        return jsonify({"message": "Please give a reason for removing this person.", "reason_required": True}), 400
    if len(reason) > MAX_REMOVAL_REASON:
        return jsonify({"message": f"Please keep the reason under {MAX_REMOVAL_REASON} characters.", "reason_required": True}), 400

    reports = User.query.filter_by(manager_id=user.id, is_active=True).count()
    if reports:
        who = "HR Operations can reassign them" if actor_role == MANAGER else "reassign them first"
        return jsonify({
            "message": f"{user.full_name} still has {reports} active direct report{'s' if reports != 1 else ''} — {who} before removing this person.",
            "active_reports": reports,
        }), 409

    user.is_active = False
    user.removed_at = datetime.utcnow()
    user.removed_by = actor_id
    user.removal_reason = reason
    # Stop pushes to their phone, and don't leave their pending leave stuck in approvers' queues.
    DeviceToken.query.filter_by(user_id=user.id).delete()
    for leave in LeaveRequest.query.filter_by(user_id=user.id, status="pending").all():
        leave.status = "cancelled"
        leave.review_comment = "Cancelled automatically — employee was removed."
    return None


def _validate_manager_id(value, employee_id=None):
    if value in (None, ""):
        return None, None
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        return None, "Please select a valid active manager."
    try:
        manager_id = int(value)
    except (TypeError, ValueError):
        return None, "Please select a valid active manager."
    if manager_id == employee_id:
        return None, "An employee cannot be their own manager."
    manager = User.query.filter_by(id=manager_id, role=MANAGER, is_active=True).first()
    if manager is None:
        return None, "Please select a valid active manager."
    return manager_id, None


@bp.get("")
@jwt_required()
def list_employees():
    q = request.args.get("q", "").strip()
    department_id = request.args.get("department_id", type=int)
    role = request.args.get("role")
    designation = request.args.get("designation", "").strip()
    employment_status = request.args.get("employment_status")
    status = request.args.get("status")
    company_name = request.args.get("company_name")
    if company_name and company_name not in PAYROLL_COMPANIES:
        return jsonify({"message": "Select one of the supported companies."}), 400

    if status == "removed":
        # Removed people: HR Operations sees everyone's, a Manager only their own reports'.
        claims, actor_id = get_jwt(), int(get_jwt_identity())
        if claims.get("role") in (HR_OPERATIONS, SUPER_ADMIN):
            query = User.query.filter_by(is_active=False)
        elif claims.get("role") == MANAGER:
            query = User.query.filter_by(is_active=False, manager_id=actor_id)
        else:
            return jsonify({"message": "You do not have permission to view removed employees."}), 403
    elif status == "resignation_pending":
        claims, actor_id = get_jwt(), int(get_jwt_identity())
        if claims.get("role") in (HR_OPERATIONS, SUPER_ADMIN):
            query = User.query.filter_by(is_active=True, employment_status="resignation_pending")
        elif claims.get("role") == MANAGER:
            query = User.query.filter_by(
                is_active=True,
                employment_status="resignation_pending",
                manager_id=actor_id,
            )
        else:
            return jsonify({"message": "You do not have permission to view pending resignation requests."}), 403
    else:
        query = User.query.filter_by(is_active=True)
    if q:
        like = f"%{q}%"
        query = query.filter(db.or_(User.full_name.ilike(like), User.employee_code.ilike(like)))
    if department_id:
        query = query.filter_by(department_id=department_id)
    if role:
        query = query.filter_by(role=role)
    if designation:
        query = query.filter_by(designation=designation)
    if company_name:
        query = query.filter_by(company_name=company_name)
    if employment_status:
        if employment_status not in {"active", "resignation_pending", "notice_period", "left"}:
            return jsonify({"message": "The selected employment status is invalid."}), 400
        query = query.filter_by(employment_status=employment_status)

    if status == "removed":
        rows = query.order_by(User.removed_at.desc(), User.full_name.asc()).all()
    else:
        rows = query.order_by(User.full_name.asc()).all()
    return jsonify([u.to_dict() for u in rows])


@bp.get("/managers")
@jwt_required()
def list_managers():
    managers = User.query.filter_by(role=MANAGER, is_active=True).order_by(User.full_name.asc()).all()
    return jsonify([{
        "id": manager.id,
        "full_name": manager.full_name,
        "designation": manager.designation,
        "email": manager.email,
        "department": manager.department.name if manager.department else None,
    } for manager in managers])


@bp.get("/<int:emp_id>")
@jwt_required()
def get_employee(emp_id):
    user = User.query.get_or_404(emp_id)
    return jsonify(user.to_dict())


@bp.get("/<int:emp_id>/compensation")
@roles_required(*CTC_MANAGEMENT_ROLES)
def get_employee_compensation(emp_id):
    user = User.query.get_or_404(emp_id)
    actor_role = get_jwt().get("role")
    actor_id = int(get_jwt_identity())
    if user.role in CTC_HIGHER_OFFICIAL_ROLES and actor_role != SUPER_ADMIN:
        return jsonify({"message": "Only a Super Admin can access a higher official's compensation."}), 403
    if actor_role in CTC_HIGHER_OFFICIAL_ROLES and actor_id == user.id:
        return jsonify({"message": "Higher officials cannot manage their own compensation."}), 403
    if actor_role == MANAGER and user.manager_id != actor_id:
        return jsonify({"message": "You can only access CTC for your own direct reports."}), 403
    structure = SalaryStructure.query.filter_by(user_id=user.id).first()
    annual_ctc = structure.annual_ctc if structure else None
    return jsonify({
        "user_id": user.id,
        "annual_ctc": format(annual_ctc, ".2f") if annual_ctc is not None else None,
    })


def _update_employee_ctc(user, value):
    try:
        annual_ctc = None if value is None else normalize_annual_ctc(value)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400

    structure = SalaryStructure.query.filter_by(user_id=user.id).first()
    if structure is None and annual_ctc is not None:
        structure = SalaryStructure(user_id=user.id)
        db.session.add(structure)
    if structure is not None:
        structure.annual_ctc = annual_ctc

    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Employee CTC update failed.")
        return jsonify({"message": "Could not update employee CTC. Please try again."}), 500
    return jsonify({
        "user_id": user.id,
        "annual_ctc": format(annual_ctc, ".2f") if annual_ctc is not None else None,
    })


def _authorize_ctc_change(user, target_role=None):
    actor_role = get_jwt().get("role")
    actor_id = int(get_jwt_identity())
    target_role = target_role or user.role
    if target_role in CTC_HIGHER_OFFICIAL_ROLES and actor_role != SUPER_ADMIN:
        return jsonify({"message": "Only a Super Admin can change a higher official's compensation."}), 403
    if actor_role in CTC_HIGHER_OFFICIAL_ROLES and actor_id == user.id:
        return jsonify({"message": "Higher officials cannot manage their own compensation."}), 403
    if actor_role == MANAGER and user.manager_id != actor_id:
        return jsonify({"message": "You can only change CTC for your own direct reports."}), 403
    return None


@bp.put("/<int:emp_id>/compensation")
@roles_required(*CTC_MANAGEMENT_ROLES)
def update_employee_compensation(emp_id):
    user = User.query.get_or_404(emp_id)
    denied = _authorize_ctc_change(user)
    if denied:
        return denied
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) != {"annual_ctc"}:
        return jsonify({"message": "Provide only the annual_ctc field."}), 400
    if payload["annual_ctc"] is None:
        return jsonify({"message": "Use the delete action to clear Annual CTC."}), 400
    return _update_employee_ctc(user, payload["annual_ctc"])


@bp.delete("/<int:emp_id>/compensation")
@roles_required(*CTC_MANAGEMENT_ROLES)
def delete_employee_compensation(emp_id):
    user = User.query.get_or_404(emp_id)
    denied = _authorize_ctc_change(user)
    if denied:
        return denied
    return _update_employee_ctc(user, None)


@bp.post("")
@roles_required(HR_OPERATIONS, MANAGER, SUPER_ADMIN)
def create_employee():
    """HR Operations can onboard anyone into any reporting line. A Manager can
    onboard someone directly into their own team — the new hire's manager_id is
    forced to the creating Manager, regardless of what's in the payload, so a
    Manager can only ever create their own direct reports."""
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"message": "Employee data must be a JSON object."}), 400
    claims = get_jwt()
    actor_id = int(get_jwt_identity())
    is_manager = claims.get("role") == MANAGER
    has_compensation = bool(COMPENSATION_FIELDS.intersection(payload))

    if has_compensation and claims.get("role") not in ADMIN_ROLES and not is_manager:
        return jsonify({"message": "You do not have permission to set employee compensation."}), 403
    if "ctc" in payload or "compensation" in payload:
        return jsonify({"message": "Use the annual_ctc field to set employee compensation."}), 400
    work_shift, shift_error = _validate_work_shift(payload.get("work_shift"))
    if shift_error:
        return jsonify({"message": shift_error}), 400
    employee_category = payload.get("employee_category")
    if employee_category in ("", None):
        employee_category = None
    elif not isinstance(employee_category, str) or employee_category not in EMPLOYEE_CATEGORIES:
        return jsonify({"message": "Select a valid employment type."}), 400
    work_shift_buffer, buffer_error = _validate_work_shift_buffer(
        payload.get("work_shift_buffer_minutes"), work_shift,
    )
    if buffer_error:
        return jsonify({"message": buffer_error}), 400
    try:
        annual_ctc = normalize_annual_ctc(payload["annual_ctc"]) if "annual_ctc" in payload and payload["annual_ctc"] not in (None, "") else None
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    requested_manager_id = actor_id if is_manager else payload.get("manager_id")
    manager_id, manager_error = _validate_manager_id(requested_manager_id)
    if manager_error:
        return jsonify({"message": manager_error}), 400

    required = ["employee_code", "full_name", "email", "password", "role"]
    missing = [f for f in required if not payload.get(f)]
    if missing:
        return jsonify({"message": f"Missing fields: {', '.join(missing)}"}), 400

    if payload["role"] not in ALL_ROLES:
        return jsonify({"message": "Invalid role."}), 400
    if payload["role"] == SUPER_ADMIN and claims.get("role") != SUPER_ADMIN:
        return jsonify({"message": "Only a Super Admin can create another Super Admin."}), 403
    if annual_ctc is not None and payload["role"] in CTC_HIGHER_OFFICIAL_ROLES and claims.get("role") != SUPER_ADMIN:
        return jsonify({"message": "Only a Super Admin can set a higher official's compensation."}), 403
    if payload["role"] == SUPER_ADMIN:
        from app.utils.org_settings import get_setting
        limit = int(get_setting("super_admin_max"))
        if _active_super_admin_count() >= limit:
            return jsonify({"message": f"The organisation already has the maximum of {limit} Super Admins (Admin Console > Settings)."}), 409
    company_name = payload.get("company_name")
    if company_name is not None and company_name not in PAYROLL_COMPANIES:
        return jsonify({"message": "Select one of the supported companies."}), 400
    department_id = payload.get("department_id")
    if department_id in (None, ""):
        department_id = None
    else:
        if isinstance(department_id, bool) or (
            isinstance(department_id, float) and not department_id.is_integer()
        ):
            return jsonify({"message": "Select a valid department."}), 400
        try:
            department_id = int(department_id)
        except (TypeError, ValueError):
            return jsonify({"message": "Select a valid department."}), 400
        if Department.query.filter_by(id=department_id).first() is None:
            return jsonify({"message": "Select a valid department."}), 400

    if User.query.filter_by(email=payload["email"].lower()).first():
        return jsonify({"message": "Email already in use."}), 409

    if User.query.filter_by(employee_code=payload["employee_code"]).first():
        return jsonify({"message": f"Employee code '{payload['employee_code']}' is already in use. Please use a different code."}), 409

    user = User(
        employee_code=payload["employee_code"],
        full_name=payload["full_name"],
        email=payload["email"].lower(),
        phone=payload.get("phone"),
        role=payload["role"],
        employee_category=employee_category,
        company_name=company_name or "Acknowledger First Pvt Ltd",
        designation=payload.get("designation"),
        department_id=department_id,
        manager_id=manager_id,
        date_of_joining=datetime.strptime(payload["date_of_joining"], "%Y-%m-%d").date()
        if payload.get("date_of_joining")
        else None,
        work_shift=work_shift,
        work_shift_buffer_minutes=work_shift_buffer,
    )
    user.set_password(payload["password"])
    db.session.add(user)
    try:
        db.session.flush()
        if annual_ctc is not None:
            db.session.add(SalaryStructure(user_id=user.id, annual_ctc=annual_ctc))
        ensure_leave_balances(user.id, date.today().year)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Employee creation failed while saving employee data.")
        return jsonify({"message": "Could not create employee. Please try again."}), 500
    return jsonify(user.to_dict()), 201


@bp.put("/<int:emp_id>")
@roles_required(HR_OPERATIONS, MANAGER, SUPER_ADMIN)
def update_employee(emp_id):
    """HR Operations can edit anyone. A Manager can only edit their own direct
    reports, and cannot reassign a report to a different manager (that stays an
    HR Operations action) — this is how a Manager 'gives rights and roles' to
    their own team without being able to reach outside it."""
    user = User.query.get_or_404(emp_id)
    claims = get_jwt()
    actor_id = int(get_jwt_identity())
    is_manager = claims.get("role") == MANAGER
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"message": "Employee data must be a JSON object."}), 400
    has_compensation = bool(COMPENSATION_FIELDS.intersection(payload))
    if has_compensation and claims.get("role") not in ADMIN_ROLES:
        return jsonify({"message": "You do not have permission to change employee compensation."}), 403
    if "ctc" in payload or "compensation" in payload:
        return jsonify({"message": "Use the annual_ctc field to update employee compensation."}), 400
    if has_compensation:
        denied = _authorize_ctc_change(user, target_role=payload.get("role", user.role))
        if denied:
            return denied
    work_shift = payload.get("work_shift", user.work_shift)
    if "work_shift" in payload:
        work_shift, shift_error = _validate_work_shift(work_shift)
        if shift_error:
            return jsonify({"message": shift_error}), 400
    employee_category = user.employee_category
    if "employee_category" in payload:
        employee_category = payload["employee_category"]
        if employee_category in ("", None):
            employee_category = None
        elif not isinstance(employee_category, str) or employee_category not in EMPLOYEE_CATEGORIES:
            return jsonify({"message": "Select a valid employment type."}), 400
    if "work_shift" in payload or "work_shift_buffer_minutes" in payload:
        buffer_default = user.work_shift_buffer_minutes or 15
        work_shift_buffer, buffer_error = _validate_work_shift_buffer(
            payload.get("work_shift_buffer_minutes"), work_shift, buffer_default,
        )
        if buffer_error:
            return jsonify({"message": buffer_error}), 400
    else:
        work_shift_buffer = user.work_shift_buffer_minutes
    try:
        annual_ctc = normalize_annual_ctc(payload["annual_ctc"]) if "annual_ctc" in payload and payload["annual_ctc"] not in (None, "") else None
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    if claims.get("role") != SUPER_ADMIN:
        # Only a Super Admin may touch a Super Admin, or hand out the role.
        if user.role == SUPER_ADMIN:
            return jsonify({"message": "Only a Super Admin can change a Super Admin."}), 403
        if payload.get("role") == SUPER_ADMIN:
            return jsonify({"message": "Only a Super Admin can grant the Super Admin role."}), 403

    if is_manager:
        if user.manager_id != actor_id:
            return jsonify({"message": "You can only edit your own direct reports."}), 403
        editable_fields = [
            "full_name", "phone", "designation", "role", "company_name",
            "work_shift", "employee_category",
        ]
    else:
        editable_fields = [
            "full_name", "phone", "designation", "department_id", "manager_id",
            "role", "company_name", "work_shift", "employee_category",
        ]

    if "company_name" in payload and payload["company_name"] not in PAYROLL_COMPANIES:
        return jsonify({"message": "Select one of the supported companies."}), 400

    manager_id = None
    if not is_manager and "manager_id" in payload:
        manager_id, manager_error = _validate_manager_id(payload["manager_id"], employee_id=user.id)
        if manager_error:
            return jsonify({"message": manager_error}), 400

    old_role = user.role
    if "role" in editable_fields and payload.get("role") and payload["role"] != user.role:
        guard_error = super_admin_role_guard(user, payload["role"], actor_id)
        if guard_error:
            return guard_error
    for field in editable_fields:
        if field in payload:
            if field == "role" and payload[field] not in ALL_ROLES:
                return jsonify({"message": "Invalid role."}), 400
            value = manager_id if field == "manager_id" else payload[field]
            if field == "work_shift":
                value = work_shift
            elif field == "employee_category":
                value = employee_category
            setattr(user, field, value)
    if "work_shift" in payload or "work_shift_buffer_minutes" in payload:
        user.work_shift_buffer_minutes = work_shift_buffer

    if payload.get("date_of_joining"):
        user.date_of_joining = datetime.strptime(payload["date_of_joining"], "%Y-%m-%d").date()
    if "is_active" in payload and not is_manager:
        if payload["is_active"] and not user.is_active:
            user.is_active = True
            user.removed_at = user.removed_by = user.removal_reason = None
        elif not payload["is_active"] and user.is_active:
            err = _remove_user(user, actor_id, claims.get("role"), payload.get("removal_reason") or "Deactivated by HR Operations")
            if err:
                db.session.rollback()
                return err

    if "annual_ctc" in payload:
        structure = SalaryStructure.query.filter_by(user_id=user.id).first()
        if structure is None and annual_ctc is not None:
            structure = SalaryStructure(user_id=user.id)
            db.session.add(structure)
        if structure is not None:
            structure.annual_ctc = annual_ctc

    if user.role != old_role:
        # New role applies on the person's next request, not after their token expires.
        user.token_version = (user.token_version or 0) + 1
        audit("role_changed", "user", user.id, {"before": old_role, "after": user.role})

    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Employee update failed while saving employee data.")
        return jsonify({"message": "Could not update employee. Please try again."}), 500
    return jsonify(user.to_dict())


@bp.post("/me/resignation")
@jwt_required()
def request_resignation():
    return jsonify({
        "message": "Use the Resignation section to submit a request through the approval workflow."
    }), 410


@bp.post("/me/resignation/withdraw")
@jwt_required()
def withdraw_resignation():
    return jsonify({
        "message": "Use the Resignation section to request an approved withdrawal."
    }), 410


@bp.post("/<int:emp_id>/resignation/review")
@jwt_required()
def review_resignation(emp_id):
    return jsonify({
        "message": "Review this request from the Resignation section at its assigned approval stage."
    }), 410


@bp.post("/<int:emp_id>/employment-status")
@jwt_required()
def update_employment_status(emp_id):
    user = User.query.get_or_404(emp_id)
    actor_id = int(get_jwt_identity())
    actor_role = get_jwt().get("role")
    can_manage_status = (
        actor_role in (HR_OPERATIONS, SUPER_ADMIN)
        or (actor_role == MANAGER and user.manager_id == actor_id)
    )
    if not can_manage_status:
        return jsonify({"message": "Only the employee's direct manager or HR Operations can update their employment status."}), 403

    payload = request.get_json(silent=True) or {}
    if (
        payload.get("employment_status") == "left"
        and ResignationRequest.query.filter_by(employee_id=user.id).filter(
            ResignationRequest.active_key.isnot(None),
            ResignationRequest.status.notin_(("rejected", "withdrawn", "revoked", "completed")),
        ).first()
    ):
        return jsonify({
            "message": "Complete the Resignation workflow and exit checklist before marking this employee as Left."
        }), 409
    if payload.get("employment_status") != "left":
        if payload.get("employment_status") == "active" and user.employment_status == "left":
            user.employment_status = "active"
            user.left_company_at = None
            db.session.commit()
            return jsonify({
                "message": f"{user.full_name}'s employment has been reactivated.",
                "employee": user.to_dict(),
            })
        return jsonify({"message": "Employment status can only be changed to Active for an employee marked as Left the company."}), 400
    if user.employment_status == "left":
        return jsonify({"message": "This employee is already marked as having left the company."}), 409

    user.employment_status = "left"
    user.left_company_at = date.today()
    db.session.commit()
    return jsonify({"message": f"{user.full_name} is marked as having left the company.", "employee": user.to_dict()})


@bp.delete("/<int:emp_id>")
@roles_required(HR_OPERATIONS, MANAGER, SUPER_ADMIN)
def remove_employee(emp_id):
    """Remove a person. HR Operations can remove anyone; a Manager only their own direct
    reports. Requires a reason, which is recorded with who/when. Reversible via /restore."""
    user = User.query.get_or_404(emp_id)
    claims = get_jwt()
    payload = request.get_json(silent=True) or {}
    err = _remove_user(user, int(get_jwt_identity()), claims.get("role"), payload.get("reason"))
    if err:
        db.session.rollback()
        return err
    db.session.commit()
    return jsonify({"message": f"{user.full_name} has been removed.", "employee": user.to_dict()})


@bp.post("/<int:emp_id>/restore")
@roles_required(HR_OPERATIONS, MANAGER, SUPER_ADMIN)
def restore_employee(emp_id):
    """Undo a removal. HR Operations can restore anyone; a Manager only someone THEY removed
    (so a manager can't overturn an HR Operations decision)."""
    user = User.query.get_or_404(emp_id)
    claims = get_jwt()
    actor_id = int(get_jwt_identity())
    if user.is_active:
        return jsonify({"message": f"{user.full_name} is not removed."}), 400
    if claims.get("role") == MANAGER and not (user.manager_id == actor_id and user.removed_by == actor_id):
        return jsonify({"message": "You can only restore a direct report that you removed yourself. Ask HR Operations."}), 403
    user.is_active = True
    user.removed_at = user.removed_by = user.removal_reason = None
    db.session.commit()
    return jsonify({"message": f"{user.full_name} has been restored.", "employee": user.to_dict()})


@bp.get("/departments")
@jwt_required()
def list_departments():
    return jsonify([d.to_dict() for d in Department.query.order_by(Department.name).all()])


@bp.post("/departments")
@roles_required(HR_OPERATIONS, SUPER_ADMIN)
def create_department():
    payload = request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    if not name:
        return jsonify({"message": "Department name is required."}), 400
    if Department.query.filter_by(name=name).first():
        return jsonify({"message": "Department already exists."}), 409

    dept = Department(name=name)
    db.session.add(dept)
    db.session.commit()
    return jsonify(dept.to_dict()), 201


@bp.post("/convert-candidate/<int:candidate_id>")
@roles_required(HR_OPERATIONS, HR_RECRUITER, SUPER_ADMIN)
def convert_candidate_to_employee(candidate_id):
    """Hire -> Employee handoff (Section 15 of the Recruiter Specification).
    Pre-fills from the candidate/offer; recruiter/admin supplies the fields the
    candidate record doesn't have (employee code, role, manager, password)."""
    from app.models import Candidate, Offer
    from app.utils.audit import log_action

    candidate = Candidate.query.get_or_404(candidate_id)
    if candidate.stage != "hired":
        return jsonify({"message": "Only a candidate at the Hired stage can be converted."}), 400
    if candidate.linked_employee_id:
        return jsonify({"message": "This candidate has already been converted to an employee."}), 400
    if candidate.job and candidate.job.requisition_type == "client":
        # Sourced for a vendor's role, not for AnametaIOT: they must never become
        # an internal employee. They are placed with the vendor instead (Vendors ->
        # Assign Hire), which creates a limited Contract Employee login only when
        # the placement is a contract one.
        return jsonify({"message": "This candidate was sourced for a client requisition. Place them with the vendor instead of converting them to an AnametaIOT employee."}), 400

    payload = request.get_json(silent=True) or {}
    required = ["employee_code", "password", "role"]
    missing = [f for f in required if not payload.get(f)]
    if missing:
        return jsonify({"message": f"Missing fields: {', '.join(missing)}"}), 400
    if payload["role"] not in ALL_ROLES:
        return jsonify({"message": "Invalid role."}), 400
    if User.query.filter_by(employee_code=payload["employee_code"]).first():
        return jsonify({"message": f"Employee code '{payload['employee_code']}' is already in use. Please use a different code."}), 409

    accepted_offer = Offer.query.filter_by(candidate_id=candidate.id, status="accepted").first()

    user = User(
        employee_code=payload["employee_code"],
        full_name=candidate.full_name,
        email=candidate.email,
        phone=candidate.phone,
        role=payload["role"],
        designation=accepted_offer.designation if accepted_offer else payload.get("designation"),
        department_id=candidate.job.department_id if candidate.job else payload.get("department_id"),
        manager_id=payload.get("manager_id"),
        date_of_joining=accepted_offer.joining_date if accepted_offer else None,
    )
    user.set_password(payload["password"])
    db.session.add(user)
    db.session.flush()
    ensure_leave_balances(user.id, date.today().year)

    candidate.linked_employee_id = user.id
    log_action(candidate.id, "converted_to_employee", actor_id=int(get_jwt_identity()),
               detail=f"Employee #{user.id} ({user.employee_code}) created")
    db.session.commit()
    return jsonify(user.to_dict()), 201


# ============================================================================
# Roles & permissions — a Manager can extend specific approval capabilities
# to their own direct reports; HR Operations can do this for anyone.
# ============================================================================

@bp.get("/permissions/catalogue")
@jwt_required()
def permissions_catalogue():
    from app.models.permission import PERMISSION_CATALOGUE
    return jsonify([{"key": k, "label": v} for k, v in PERMISSION_CATALOGUE.items()])


def _can_manage_permissions_for(actor_claims, actor_id, target_user):
    if actor_claims.get("role") in (HR_OPERATIONS, SUPER_ADMIN):
        return True
    return actor_claims.get("role") == MANAGER and target_user.manager_id == actor_id


@bp.get("/<int:emp_id>/permissions")
@jwt_required()
def list_employee_permissions(emp_id):
    from app.models import EmployeePermission
    claims = get_jwt()
    actor_id = int(get_jwt_identity())
    target = User.query.get_or_404(emp_id)

    if actor_id != emp_id and not _can_manage_permissions_for(claims, actor_id, target):
        return jsonify({"message": "You do not have permission to view this."}), 403

    rows = EmployeePermission.query.filter_by(user_id=emp_id).all()
    return jsonify([p.to_dict() for p in rows])


@bp.post("/<int:emp_id>/permissions")
@jwt_required()
def grant_employee_permission(emp_id):
    from app.models import EmployeePermission
    from app.models.permission import PERMISSION_CATALOGUE
    claims = get_jwt()
    actor_id = int(get_jwt_identity())
    target = User.query.get_or_404(emp_id)

    if not _can_manage_permissions_for(claims, actor_id, target):
        return jsonify({"message": "You can only manage permissions for your own direct reports."}), 403

    payload = request.get_json(silent=True) or {}
    key = payload.get("permission_key")
    if key not in PERMISSION_CATALOGUE:
        return jsonify({"message": f"Unknown permission. Valid options: {list(PERMISSION_CATALOGUE.keys())}"}), 400

    if EmployeePermission.query.filter_by(user_id=emp_id, permission_key=key).first():
        return jsonify({"message": "Already granted."}), 409

    grant = EmployeePermission(user_id=emp_id, permission_key=key, granted_by=actor_id)
    db.session.add(grant)
    db.session.commit()
    return jsonify(grant.to_dict()), 201


@bp.delete("/<int:emp_id>/permissions/<string:permission_key>")
@jwt_required()
def revoke_employee_permission(emp_id, permission_key):
    from app.models import EmployeePermission
    claims = get_jwt()
    actor_id = int(get_jwt_identity())
    target = User.query.get_or_404(emp_id)

    if not _can_manage_permissions_for(claims, actor_id, target):
        return jsonify({"message": "You can only manage permissions for your own direct reports."}), 403

    grant = EmployeePermission.query.filter_by(user_id=emp_id, permission_key=permission_key).first()
    if grant:
        db.session.delete(grant)
        db.session.commit()
    return jsonify({"message": "Revoked."})


# ============================================================================
# Performance snapshot — used by the Manager's employee detail view
# ============================================================================

@bp.get("/<int:emp_id>/performance-snapshot")
@jwt_required()
def performance_snapshot(emp_id):
    """A general-purpose performance view for any employee (attendance +
    leave usage). Recruiters additionally get their recruiting stats via
    the existing /api/dashboard/recruiter-performance endpoint — this one
    covers everyone else so a Manager always has something to look at."""
    from datetime import date
    from app.models import Attendance, LeaveRequest

    target = User.query.get_or_404(emp_id)
    today = date.today()
    month_start = today.replace(day=1)

    present_days = Attendance.query.filter(
        Attendance.user_id == emp_id,
        Attendance.work_date >= month_start,
        Attendance.status.in_(["present", "half_day", "regularized"]),
    ).count()

    year_start = date(today.year, 1, 1)
    year_end = date(today.year, 12, 31)
    approved_leave = LeaveRequest.query.filter(
        LeaveRequest.user_id == emp_id,
        LeaveRequest.status == "approved",
        LeaveRequest.start_date <= year_end,
        LeaveRequest.end_date >= year_start,
    ).all()
    leave_taken_this_year = sum(
        (min(leave.end_date, year_end) - max(leave.start_date, year_start)).days + 1
        for leave in approved_leave
    )

    pending_leave_requests = LeaveRequest.query.filter_by(user_id=emp_id, status="pending").count()

    return jsonify({
        "employee": target.to_dict(),
        "present_days_this_month": present_days,
        "leave_days_taken_this_year": leave_taken_this_year,
        "pending_leave_requests": pending_leave_requests,
        "is_recruiter": target.role == "hr_recruiter",
    })
