"""Super Admin Console API (/api/admin).

Everything here is Super Admin only. It adds organisation-wide oversight on top of
the normal modules (which Super Admin can also use directly): command centre,
one approvals inbox, user & access control, the audit log, settings, data-health
checks and a read-only "view as" mode.
"""
import secrets
from datetime import date, datetime, timedelta

from flask import Blueprint, jsonify, request
from flask_jwt_extended import create_access_token, get_jwt, get_jwt_identity
from sqlalchemy import func

from app.extensions import db
from app.models import (
    Attendance, AuditLog, Candidate, ImpersonationSession, InsurancePolicy, JobPosting,
    LeaveRequest, Offer, OrgSetting, Payslip, ResignationRequest, User, VendorAgreement,
    VendorInvoice, EmployeePermission, PERMISSION_CATALOGUE, ContractExitRequest,
)
from app import roles as R
from app.roles import ALL_ROLES, ROLE_LABELS, SUPER_ADMIN, CONTRACT_EMPLOYEE
from app.utils.audit import audit
from app.utils.excel import xlsx_response
from app.utils.org_settings import DEFAULTS, all_settings, get_setting, validate_setting
from app.utils.pagination import paginate
from app.utils.security import roles_required

bp = Blueprint("admin", __name__, url_prefix="/api/admin")

TERMINAL_RESIGNATION_STATUSES = ("rejected", "withdrawn", "revoked", "completed")


def _actor_id():
    return int(get_jwt_identity())


def _actor():
    return db.session.get(User, _actor_id())


def _iso(value):
    return value.isoformat() if value else None


def _require_password(payload):
    actor = _actor()
    if not actor or not actor.check_password((payload or {}).get("confirm_password") or ""):
        return jsonify({"message": "Please re-enter your password to confirm this action.", "password_required": True}), 403
    return None


# ---------------------------------------------------------------------------
# Command Centre
# ---------------------------------------------------------------------------

@bp.get("/command-centre")
@roles_required(SUPER_ADMIN)
def command_centre():
    today = date.today()
    month_start = today.replace(day=1)
    quarter_start = date(today.year, 3 * ((today.month - 1) // 3) + 1, 1)
    in_30 = today + timedelta(days=30)

    active = User.query.filter(User.is_active.is_(True))
    by_company = dict(
        db.session.query(User.company_name, func.count(User.id))
        .filter(User.is_active.is_(True)).group_by(User.company_name).all()
    )
    by_role = dict(
        db.session.query(User.role, func.count(User.id))
        .filter(User.is_active.is_(True)).group_by(User.role).all()
    )

    present_today = Attendance.query.filter(
        Attendance.work_date == today, Attendance.status.in_(("present", "regularized", "late", "half_day"))
    ).count()
    on_leave_today = LeaveRequest.query.filter(
        LeaveRequest.status == "approved", LeaveRequest.start_date <= today, LeaveRequest.end_date >= today
    ).count()

    pending = {
        "leave": LeaveRequest.query.filter_by(status="pending").count(),
        "regularization": Attendance.query.filter_by(regularization_status="pending").count(),
        "offers": Offer.query.filter_by(status="pending_approval").count(),
        "job_posts": JobPosting.query.filter_by(requisition_status="pending_approval").count(),
        "vendor_invoices": VendorInvoice.query.filter_by(status="pending_approval").count(),
        "resignations": ResignationRequest.query.filter(
            ResignationRequest.status.notin_(TERMINAL_RESIGNATION_STATUSES)
        ).count(),
        "contract_exits": ContractExitRequest.query.filter_by(status="pending").count(),
    }
    pending["total"] = sum(pending.values())

    payslips_month = dict(
        db.session.query(Payslip.status, func.count(Payslip.id))
        .filter(Payslip.month == today.month, Payslip.year == today.year)
        .group_by(Payslip.status).all()
    )

    return jsonify({
        "today": today.isoformat(),
        "people": {
            "active": active.count(),
            "inactive": User.query.filter(User.is_active.is_(False)).count(),
            "contract": active.filter(User.role == CONTRACT_EMPLOYEE).count(),
            "joined_this_month": active.filter(User.date_of_joining >= month_start).count(),
            "left_this_quarter": User.query.filter(
                db.or_(User.left_company_at >= quarter_start, User.removed_at >= datetime.combine(quarter_start, datetime.min.time()))
            ).count(),
            "by_company": [{"company": k or "—", "count": v} for k, v in sorted(by_company.items(), key=lambda kv: -kv[1])],
            "by_role": [{"role": k, "label": ROLE_LABELS.get(k, k), "count": v} for k, v in sorted(by_role.items(), key=lambda kv: -kv[1])],
        },
        "attendance": {"present_today": present_today, "on_leave_today": on_leave_today},
        "pending": pending,
        "payroll": {
            "month": today.month, "year": today.year,
            "by_status": payslips_month,
            "total": sum(payslips_month.values()),
        },
        "recruitment": {
            "open_positions": JobPosting.query.filter_by(status="open").count(),
            "active_candidates": Candidate.query.filter(Candidate.stage.notin_(("hired", "rejected"))).count(),
        },
        "expiring": {
            "vendor_agreements_30d": VendorAgreement.query.filter(
                VendorAgreement.status == "active", VendorAgreement.effective_to.isnot(None),
                VendorAgreement.effective_to >= today, VendorAgreement.effective_to <= in_30,
            ).count(),
            "insurance_30d": InsurancePolicy.query.filter(
                InsurancePolicy.status == "active",
                InsurancePolicy.policy_expiry_date >= today, InsurancePolicy.policy_expiry_date <= in_30,
            ).count(),
        },
        "security": {
            "super_admins": User.query.filter_by(role=SUPER_ADMIN, is_active=True).count(),
            "super_admin_max": get_setting("super_admin_max"),
            "locked_accounts": User.query.filter(User.locked_until > datetime.utcnow()).count(),
            "never_signed_in": active.filter(User.last_login_at.is_(None)).count(),
            "two_factor_on": active.filter(User.totp_enabled.is_(True)).count(),
        },
    })


# ---------------------------------------------------------------------------
# Approvals Inbox — every pending decision across modules, in one list
# ---------------------------------------------------------------------------

def _name(user_id):
    user = db.session.get(User, user_id) if user_id else None
    return user.full_name if user else None


@bp.get("/approvals")
@roles_required(SUPER_ADMIN)
def approvals_inbox():
    items = []
    for row in LeaveRequest.query.filter_by(status="pending").all():
        type_name = row.leave_type.name if row.leave_type else "Leave"
        items.append({
            "key": f"leave-{row.id}", "type": "leave", "type_label": "Leave", "id": row.id,
            "title": f"{type_name}: {_iso(row.start_date)} to {_iso(row.end_date)}",
            "person": row.user.full_name if row.user else None,
            "detail": row.reason, "submitted_at": _iso(row.created_at),
            "approve": {"method": "post", "url": f"/leave/{row.id}/decision", "body": {"decision": "approved"}},
            "reject": {"method": "post", "url": f"/leave/{row.id}/decision", "body": {"decision": "rejected"}, "comment_key": "comment"},
            "open_path": "/leave",
        })
    for row in Attendance.query.filter_by(regularization_status="pending").all():
        items.append({
            "key": f"regularization-{row.id}", "type": "regularization", "type_label": "Regularisation", "id": row.id,
            "title": f"Attendance for {_iso(row.work_date)}",
            "person": _name(row.user_id),
            "detail": row.regularization_note, "submitted_at": _iso(row.regularization_requested_at),
            "approve": {"method": "post", "url": f"/attendance/regularization-requests/{row.id}/approve", "body": {}},
            "reject": {"method": "post", "url": f"/attendance/regularization-requests/{row.id}/reject", "body": {}, "comment_key": "comment", "comment_required": True},
            "open_path": "/attendance?tab=approvals",
        })
    for row in Offer.query.filter_by(status="pending_approval").all():
        candidate = db.session.get(Candidate, row.candidate_id)
        items.append({
            "key": f"offer-{row.id}", "type": "offer", "type_label": "Offer", "id": row.id,
            "title": f"{row.designation} — ₹{row.salary:,.0f}",
            "person": candidate.full_name if candidate else None,
            "detail": f"Joining {_iso(row.joining_date)}", "submitted_at": _iso(row.created_at),
            "approve": {"method": "post", "url": f"/offers/{row.id}/approve", "body": {}},
            "reject": {"method": "post", "url": f"/offers/{row.id}/reject", "body": {}, "comment_key": "comment"},
            "open_path": "/recruitment",
        })
    for row in JobPosting.query.filter_by(requisition_status="pending_approval").all():
        items.append({
            "key": f"job-{row.id}", "type": "job_post", "type_label": "Job post", "id": row.id,
            "title": row.title, "person": _name(row.created_by),
            "detail": f"{row.openings or 1} opening(s), {row.requisition_type}", "submitted_at": _iso(row.created_at),
            "approve": {"method": "post", "url": f"/recruitment/jobs/{row.id}/approve", "body": {}},
            "reject": {"method": "post", "url": f"/recruitment/jobs/{row.id}/reject", "body": {}},
            "open_path": "/recruitment",
        })
    for row in VendorInvoice.query.filter_by(status="pending_approval").all():
        items.append({
            "key": f"invoice-{row.id}", "type": "vendor_invoice", "type_label": "Vendor invoice", "id": row.id,
            "title": f"{row.invoice_number} — ₹{(row.total_amount or 0):,.2f}",
            "person": row.vendor.name if row.vendor else None,
            "detail": f"Invoice date {_iso(row.invoice_date)}", "submitted_at": _iso(row.generated_at),
            "approve": {"method": "post", "url": f"/vendors/invoices/{row.id}/approve", "body": {}},
            "reject": {"method": "post", "url": f"/vendors/invoices/{row.id}/reject", "body": {}, "comment_key": "comment"},
            "open_path": "/vendors",
        })
    for row in ResignationRequest.query.filter(ResignationRequest.status.notin_(TERMINAL_RESIGNATION_STATUSES)).all():
        items.append({
            "key": f"resignation-{row.id}", "type": "resignation", "type_label": "Resignation", "id": row.id,
            "title": f"Stage: {(row.current_stage or row.status or '').replace('_', ' ')}",
            "person": _name(row.employee_id),
            "detail": f"Proposed last day {_iso(row.proposed_last_working_date)}", "submitted_at": _iso(row.created_at),
            "approve": None, "reject": None,  # multi-stage decision with dates: decided on the Resignation screen
            "open_path": "/resignation",
        })
    for row in ContractExitRequest.query.filter_by(status="pending").all():
        items.append({
            "key": f"contract-exit-{row.id}", "type": "contract_exit", "type_label": "Contract exit", "id": row.id,
            "title": f"Last working day {_iso(row.last_working_date)}",
            "person": row.user.full_name if row.user else None,
            "detail": row.reason, "submitted_at": _iso(row.created_at),
            "approve": {"method": "post", "url": f"/contract-exit/{row.id}/decision", "body": {"decision": "approved"}},
            "reject": {"method": "post", "url": f"/contract-exit/{row.id}/decision", "body": {"decision": "rejected"},
                       "comment_key": "comment", "comment_required": True},
            "open_path": "/resignation?tab=contract",
        })
    items.sort(key=lambda item: item.get("submitted_at") or "")
    counts = {}
    for item in items:
        counts[item["type"]] = counts.get(item["type"], 0) + 1
    return jsonify({"items": items, "counts": counts, "total": len(items)})


# ---------------------------------------------------------------------------
# Users & Access
# ---------------------------------------------------------------------------

def _user_row(user):
    now = datetime.utcnow()
    return {
        "id": user.id,
        "employee_code": user.employee_code,
        "full_name": user.full_name,
        "email": user.email,
        "phone": user.phone,
        "role": user.role,
        "role_label": ROLE_LABELS.get(user.role, user.role),
        "company_name": user.company_name,
        "designation": user.designation,
        "department": user.department.name if user.department else None,
        "manager_name": user.manager.full_name if user.manager else None,
        "is_active": bool(user.is_active),
        "employment_status": user.employment_status,
        "date_of_joining": _iso(user.date_of_joining),
        "last_login_at": _iso(user.last_login_at),
        "locked": bool(user.locked_until and user.locked_until > now),
        "locked_until": _iso(user.locked_until),
        "totp_enabled": bool(user.totp_enabled),
        "restrict_to_office": bool(user.restrict_to_office),
        "permissions": [p.permission_key for p in EmployeePermission.query.filter_by(user_id=user.id).all()],
    }


USER_SORTS = {
    "name": User.full_name, "code": User.employee_code, "email": User.email, "role": User.role,
    "company": User.company_name, "joined": User.date_of_joining, "last_login": User.last_login_at,
    "created": User.created_at,
}


def _filtered_users():
    query = User.query
    args = request.args
    if args.get("role"):
        query = query.filter(User.role == args["role"])
    if args.get("company"):
        query = query.filter(User.company_name == args["company"])
    status = args.get("status", "active")
    if status == "active":
        query = query.filter(User.is_active.is_(True))
    elif status == "inactive":
        query = query.filter(User.is_active.is_(False))
    if args.get("locked") == "1":
        query = query.filter(User.locked_until > datetime.utcnow())
    if args.get("two_factor") == "on":
        query = query.filter(User.totp_enabled.is_(True))
    elif args.get("two_factor") == "off":
        query = query.filter(User.totp_enabled.is_(False))
    return query


@bp.get("/users")
@roles_required(SUPER_ADMIN)
def list_users():
    items, meta = paginate(
        _filtered_users(), request.args, USER_SORTS,
        search_columns=[User.full_name, User.employee_code, User.email, User.phone, User.designation],
        default_sort="name",
    )
    return jsonify({"items": [_user_row(u) for u in items], **meta})


@bp.get("/users/export")
@roles_required(SUPER_ADMIN)
def export_users():
    args = request.args.to_dict()
    args["page_size"] = 100000
    args["page"] = 1
    items, _ = paginate(_filtered_users(), args, USER_SORTS,
                        search_columns=[User.full_name, User.employee_code, User.email, User.phone, User.designation],
                        default_sort="name")
    headers = ["Code", "Name", "Email", "Phone", "Role", "Company", "Designation", "Department", "Manager",
               "Active", "Joined", "Last sign-in (UTC)", "Locked", "2FA", "Delegated permissions"]
    rows = []
    for user in items:
        row = _user_row(user)
        rows.append([row["employee_code"], row["full_name"], row["email"], row["phone"], row["role_label"],
                     row["company_name"], row["designation"], row["department"], row["manager_name"],
                     "Yes" if row["is_active"] else "No", row["date_of_joining"], row["last_login_at"],
                     "Yes" if row["locked"] else "No", "On" if row["totp_enabled"] else "Off",
                     ", ".join(row["permissions"])])
    return xlsx_response([{"name": "Users", "headers": headers, "rows": rows}], "Users_and_Access")


def _target_or_404(user_id):
    return User.query.get_or_404(user_id)


@bp.post("/users/<int:user_id>/role")
@roles_required(SUPER_ADMIN)
def change_role(user_id):
    from app.routes.employees import super_admin_role_guard
    payload = request.get_json(silent=True) or {}
    new_role = payload.get("role")
    if new_role not in ALL_ROLES:
        return jsonify({"message": "Choose a valid role."}), 400
    user = _target_or_404(user_id)
    if new_role == user.role:
        return jsonify({"message": "That is already their role."}), 400
    if new_role == SUPER_ADMIN or user.role == SUPER_ADMIN:
        error = _require_password(payload)
        if error:
            return error
    error = super_admin_role_guard(user, new_role, _actor_id())
    if error:
        return error
    old_role = user.role
    user.role = new_role
    user.token_version = (user.token_version or 0) + 1
    audit("role_changed", "user", user.id, {"before": old_role, "after": new_role})
    db.session.commit()
    return jsonify({"message": f"{user.full_name} is now {ROLE_LABELS.get(new_role, new_role)}.", "user": _user_row(user)})


@bp.post("/users/<int:user_id>/force-logout")
@roles_required(SUPER_ADMIN)
def force_logout(user_id):
    user = _target_or_404(user_id)
    user.token_version = (user.token_version or 0) + 1
    audit("force_logout", "user", user.id)
    db.session.commit()
    return jsonify({"message": f"{user.full_name} has been signed out on every device."})


@bp.post("/users/<int:user_id>/reset-password")
@roles_required(SUPER_ADMIN)
def reset_password(user_id):
    user = _target_or_404(user_id)
    payload = request.get_json(silent=True) or {}
    new_password = payload.get("new_password") or ""
    generated = False
    if not new_password:
        new_password = "Hr@" + secrets.token_urlsafe(6)
        generated = True
    if len(new_password) < 8:
        return jsonify({"message": "Password must be at least 8 characters."}), 400
    user.set_password(new_password)
    user.token_version = (user.token_version or 0) + 1
    user.failed_login_count = 0
    user.locked_until = None
    audit("password_reset_by_admin", "user", user.id, {"generated": generated})
    db.session.commit()
    return jsonify({
        "message": f"Password reset for {user.full_name}. They have been signed out everywhere.",
        "temporary_password": new_password if generated else None,
    })


@bp.post("/users/<int:user_id>/unlock")
@roles_required(SUPER_ADMIN)
def unlock_user(user_id):
    user = _target_or_404(user_id)
    user.locked_until = None
    user.failed_login_count = 0
    audit("account_unlocked", "user", user.id)
    db.session.commit()
    return jsonify({"message": f"{user.full_name} can sign in again."})


@bp.post("/users/<int:user_id>/reset-2fa")
@roles_required(SUPER_ADMIN)
def reset_two_factor(user_id):
    user = _target_or_404(user_id)
    user.totp_enabled = False
    user.totp_secret = None
    user.token_version = (user.token_version or 0) + 1
    audit("2fa_reset_by_admin", "user", user.id)
    db.session.commit()
    return jsonify({"message": f"Two-factor sign-in was reset for {user.full_name}. They can enrol again."})


@bp.post("/users/<int:user_id>/permissions")
@roles_required(SUPER_ADMIN)
def set_permissions(user_id):
    """Replace a person's delegated permissions with the given list."""
    user = _target_or_404(user_id)
    keys = (request.get_json(silent=True) or {}).get("permissions")
    if not isinstance(keys, list) or any(k not in PERMISSION_CATALOGUE for k in keys):
        return jsonify({"message": "Choose permissions from the catalogue."}), 400
    existing = {p.permission_key: p for p in EmployeePermission.query.filter_by(user_id=user.id).all()}
    for key, row in existing.items():
        if key not in keys:
            db.session.delete(row)
    for key in keys:
        if key not in existing:
            db.session.add(EmployeePermission(user_id=user.id, permission_key=key, granted_by=_actor_id()))
    audit("permissions_set", "user", user.id, {"before": sorted(existing), "after": sorted(keys)})
    db.session.commit()
    return jsonify({"message": "Permissions updated.", "user": _user_row(user)})


@bp.post("/users/bulk")
@roles_required(SUPER_ADMIN)
def bulk_users():
    from app.routes.employees import _remove_user
    payload = request.get_json(silent=True) or {}
    action = payload.get("action")
    ids = payload.get("ids")
    if action not in ("deactivate", "activate", "force_logout", "unlock"):
        return jsonify({"message": "Unknown bulk action."}), 400
    if not isinstance(ids, list) or not ids or not all(isinstance(i, int) for i in ids):
        return jsonify({"message": "Select at least one person."}), 400
    if action == "deactivate":
        error = _require_password(payload)
        if error:
            return error
    done, skipped = [], []
    for user in User.query.filter(User.id.in_(ids)).all():
        if action == "deactivate":
            err = _remove_user(user, _actor_id(), SUPER_ADMIN, payload.get("reason") or "Bulk deactivation by Super Admin")
            if err:
                skipped.append({"id": user.id, "name": user.full_name, "reason": err[0].get_json().get("message")})
                continue
        elif action == "activate":
            if user.is_active:
                skipped.append({"id": user.id, "name": user.full_name, "reason": "Already active."})
                continue
            user.is_active = True
            user.removed_at = user.removed_by = user.removal_reason = None
        elif action == "force_logout":
            user.token_version = (user.token_version or 0) + 1
        elif action == "unlock":
            user.locked_until = None
            user.failed_login_count = 0
        done.append(user.id)
    audit(f"bulk_{action}", "user", None, {"ids": done, "skipped": [s["id"] for s in skipped]})
    db.session.commit()
    return jsonify({"message": f"{len(done)} updated, {len(skipped)} skipped.", "done": done, "skipped": skipped})


@bp.post("/sign-out-everyone")
@roles_required(SUPER_ADMIN)
def sign_out_everyone():
    error = _require_password(request.get_json(silent=True) or {})
    if error:
        return error
    actor_id = _actor_id()
    User.query.filter(User.id != actor_id).update(
        {User.token_version: User.token_version + 1}, synchronize_session=False
    )
    audit("sign_out_everyone", "user", None)
    db.session.commit()
    return jsonify({"message": "Everyone except you has been signed out. They will need to sign in again."})


# ---------------------------------------------------------------------------
# Role → capability matrix (read-only, generated from app/roles.py)
# ---------------------------------------------------------------------------

CAPABILITIES = [
    ("Clock in / out", "ROLES_WITH_CLOCK_IN_OUT"),
    ("Approve leave & regularisation", "APPROVER_ROLES"),
    ("Org admin (employees, policies)", "ADMIN_ROLES"),
    ("See everyone's attendance", "ATTENDANCE_FULL_ACCESS_ROLES"),
    ("Office geofences", "OFFICE_ADMIN_ROLES"),
    ("View payroll", "PAYROLL_VIEW_ROLES"),
    ("Edit payroll", "PAYROLL_EDIT_ROLES"),
    ("Insurance management", "INSURANCE_MANAGEMENT_ROLES"),
    ("Recruitment", "RECRUITMENT_ROLES"),
    ("Recruiter overview", "RECRUITER_OVERVIEW_ROLES"),
    ("Create vendors", "VENDOR_CREATE_ROLES"),
    ("Manage vendors", "VENDOR_MANAGEMENT_ROLES"),
    ("View vendors", "VENDOR_VIEW_ROLES"),
    ("Approve vendor invoices", "VENDOR_APPROVER_ROLES"),
]


@bp.get("/role-matrix")
@roles_required(SUPER_ADMIN)
def role_matrix():
    counts = dict(db.session.query(User.role, func.count(User.id)).filter(User.is_active.is_(True)).group_by(User.role).all())
    return jsonify({
        "roles": [{"role": r, "label": ROLE_LABELS.get(r, r), "active_users": counts.get(r, 0)} for r in ALL_ROLES],
        "capabilities": [
            {"label": label, "roles": [r for r in ALL_ROLES if r == SUPER_ADMIN or r in getattr(R, attr, [])]}
            for label, attr in CAPABILITIES
        ],
        "permission_catalogue": [{"key": k, "label": v} for k, v in PERMISSION_CATALOGUE.items()],
    })


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------

AUDIT_SORTS = {"time": AuditLog.created_at, "action": AuditLog.action, "status": AuditLog.status_code,
               "actor": AuditLog.actor_id, "path": AuditLog.path}


def _filtered_audit():
    query = AuditLog.query
    args = request.args
    if args.get("actor_id", type=int):
        query = query.filter(AuditLog.actor_id == args.get("actor_id", type=int))
    if args.get("action"):
        query = query.filter(AuditLog.action.ilike(f"%{args['action']}%"))
    if args.get("method"):
        query = query.filter(AuditLog.method == args["method"].upper())
    if args.get("module"):
        query = query.filter(AuditLog.entity_type == args["module"])
    if args.get("outcome") == "failed":
        query = query.filter(AuditLog.status_code >= 400)
    elif args.get("outcome") == "ok":
        query = query.filter(AuditLog.status_code < 400)
    for key, op in (("from", "ge"), ("to", "le")):
        if args.get(key):
            try:
                day = datetime.strptime(args[key], "%Y-%m-%d")
            except ValueError:
                continue
            query = query.filter(AuditLog.created_at >= day) if op == "ge" else query.filter(
                AuditLog.created_at < day + timedelta(days=1))
    return query.outerjoin(User, AuditLog.actor_id == User.id)


AUDIT_SEARCH = [AuditLog.action, AuditLog.path, AuditLog.entity_id, AuditLog.ip, User.full_name, User.employee_code]


@bp.get("/audit-logs")
@roles_required(SUPER_ADMIN)
def audit_logs():
    items, meta = paginate(_filtered_audit(), request.args, AUDIT_SORTS, AUDIT_SEARCH, default_sort="-time")
    modules = [m for (m,) in db.session.query(AuditLog.entity_type).distinct().all() if m]
    return jsonify({"items": [row.to_dict() for row in items], "modules": sorted(modules), **meta})


@bp.get("/audit-logs/export")
@roles_required(SUPER_ADMIN)
def export_audit_logs():
    args = request.args.to_dict()
    args.update({"page": 1, "page_size": 50000})
    items, _ = paginate(_filtered_audit(), args, AUDIT_SORTS, AUDIT_SEARCH, default_sort="-time")
    headers = ["Time (UTC)", "Person", "Code", "Role", "Viewed-as by", "Action", "Module", "Record", "Method",
               "Path", "Result", "IP", "Details"]
    rows = [[
        r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else "", r.actor.full_name if r.actor else "",
        r.actor.employee_code if r.actor else "", ROLE_LABELS.get(r.actor_role, r.actor_role or ""),
        r.impersonator_id or "", r.action, r.entity_type or "", r.entity_id or "", r.method or "", r.path or "",
        r.status_code or "", r.ip or "", str(r.detail) if r.detail is not None else "",
    ] for r in items]
    return xlsx_response([{"name": "Audit log", "headers": headers, "rows": rows}], "Audit_Log")


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

@bp.get("/settings")
@roles_required(SUPER_ADMIN)
def get_settings():
    return jsonify({"settings": all_settings(), "defaults": DEFAULTS})


@bp.put("/settings")
@roles_required(SUPER_ADMIN)
def update_settings():
    payload = request.get_json(silent=True) or {}
    updates = payload.get("settings")
    if not isinstance(updates, dict) or not updates:
        return jsonify({"message": "Nothing to save."}), 400
    cleaned = {}
    for key, value in updates.items():
        value, error = validate_setting(key, value)
        if error:
            return jsonify({"message": error}), 400
        cleaned[key] = value
    if "super_admin_max" in cleaned:
        current = User.query.filter_by(role=SUPER_ADMIN, is_active=True).count()
        if cleaned["super_admin_max"] < current:
            return jsonify({"message": f"There are already {current} active Super Admins; the limit can't be lower."}), 409
    before = all_settings()
    for key, value in cleaned.items():
        row = db.session.get(OrgSetting, key)
        if row is None:
            row = OrgSetting(key=key)
            db.session.add(row)
        row.value = value
        row.updated_by = _actor_id()
    audit("settings_changed", "settings", None, {"before": {k: before[k] for k in cleaned}, "after": cleaned})
    db.session.commit()
    return jsonify({"message": "Settings saved.", "settings": all_settings()})


# ---------------------------------------------------------------------------
# System health
# ---------------------------------------------------------------------------

@bp.get("/system/health")
@roles_required(SUPER_ADMIN)
def system_health():
    from app.utils.companies import PAYROLL_COMPANIES
    active = User.query.filter(User.is_active.is_(True))
    staff = active.filter(User.role.notin_((SUPER_ADMIN,)))
    today = date.today()
    last_month = (today.replace(day=1) - timedelta(days=1))
    have_payslip = db.session.query(Payslip.user_id).filter(
        Payslip.month == last_month.month, Payslip.year == last_month.year)

    def sample(query, limit=50):
        return [{"id": u.id, "code": u.employee_code, "name": u.full_name, "role": ROLE_LABELS.get(u.role, u.role)}
                for u in query.order_by(User.full_name).limit(limit).all()]

    checks = [
        ("no_manager", "Active staff without a manager",
         staff.filter(User.manager_id.is_(None), User.role.notin_((R.MANAGER, R.HR_OPERATIONS)))),
        ("bad_company", "Active people with a company that is not in the payroll list",
         active.filter(db.or_(User.company_name.is_(None), User.company_name.notin_(PAYROLL_COMPANIES)))),
        ("no_shift", "Clock-in staff without a work shift",
         active.filter(User.role.in_(R.ROLES_WITH_CLOCK_IN_OUT), User.work_shift.is_(None))),
        ("no_joining_date", "Active people without a joining date", active.filter(User.date_of_joining.is_(None))),
        ("missing_payslip", f"Active staff with no payslip for {last_month.strftime('%b %Y')}",
         staff.filter(User.role != CONTRACT_EMPLOYEE, User.date_of_joining <= last_month, User.id.notin_(have_payslip))),
        ("contract_missing_payslip", f"Contract users with no published payslip for {last_month.strftime('%b %Y')} (Contract Payroll)",
         active.filter(User.role == CONTRACT_EMPLOYEE, User.date_of_joining <= last_month, User.id.notin_(
             db.session.query(Payslip.user_id).filter(
                 Payslip.month == last_month.month, Payslip.year == last_month.year,
                 Payslip.status.in_(("published", "updated", "paid")))))),
        ("never_signed_in", "Active accounts that never signed in", active.filter(User.last_login_at.is_(None))),
        ("locked", "Locked accounts", User.query.filter(User.locked_until > datetime.utcnow())),
        ("super_admin_no_2fa", "Super Admins without two-factor sign-in",
         active.filter(User.role == SUPER_ADMIN, User.totp_enabled.is_(False))),
    ]
    results = []
    for key, label, query in checks:
        count = query.count()
        results.append({"key": key, "label": label, "count": count, "status": "ok" if count == 0 else "warn",
                        "people": sample(query) if count else []})

    tables = {}
    for model in (User, Attendance, LeaveRequest, Payslip, Candidate, VendorInvoice, AuditLog):
        tables[model.__tablename__] = db.session.query(func.count()).select_from(model).scalar()

    open_view_as = ImpersonationSession.query.filter(ImpersonationSession.ended_at.is_(None)).count()
    return jsonify({
        "checks": results,
        "tables": tables,
        "database": db.engine.dialect.name,
        "server_time_utc": datetime.utcnow().isoformat(),
        "open_view_as_sessions": open_view_as,
        "settings": all_settings(),
    })


# ---------------------------------------------------------------------------
# Read-only "view as"
# ---------------------------------------------------------------------------

@bp.post("/view-as/<int:user_id>")
@roles_required(SUPER_ADMIN)
def start_view_as(user_id):
    claims = get_jwt()
    if claims.get("ro"):
        return jsonify({"message": "Exit the current view-as first."}), 409
    target = _target_or_404(user_id)
    if target.id == _actor_id():
        return jsonify({"message": "Pick someone other than yourself."}), 400
    if not target.is_active:
        return jsonify({"message": "That account is not active."}), 400
    payload = request.get_json(silent=True) or {}
    minutes = int(get_setting("view_as_minutes"))
    session = ImpersonationSession(
        super_admin_id=_actor_id(), target_user_id=target.id,
        reason=(payload.get("reason") or "")[:255] or None,
        ip=(request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.remote_addr or "")[:64],
    )
    db.session.add(session)
    db.session.flush()
    token = create_access_token(
        identity=str(target.id),
        additional_claims={
            "role": target.role, "name": target.full_name, "employee_code": target.employee_code,
            "tv": target.token_version or 0, "ro": True, "imp": _actor_id(), "isid": session.id,
        },
        expires_delta=timedelta(minutes=minutes),
    )
    audit("view_as_started", "user", target.id, {"session_id": session.id, "reason": session.reason})
    db.session.commit()
    from app.roles import ROLES_WITH_CLOCK_IN_OUT
    return jsonify({
        "access_token": token,
        "session_id": session.id,
        "expires_in_minutes": minutes,
        "user": target.to_dict(),
        "role_label": ROLE_LABELS.get(target.role, target.role),
        "has_clock_in_out": target.role in ROLES_WITH_CLOCK_IN_OUT,
    })


@bp.post("/view-as/end")
def end_view_as():
    """Called with the view-as token (or the Super Admin's own token + session_id)."""
    from flask_jwt_extended import verify_jwt_in_request
    verify_jwt_in_request()
    claims = get_jwt()
    session_id = claims.get("isid") or (request.get_json(silent=True) or {}).get("session_id")
    if not session_id:
        return jsonify({"message": "No view-as session."}), 400
    session = db.session.get(ImpersonationSession, int(session_id))
    if session is None:
        return jsonify({"message": "No view-as session."}), 404
    caller = claims.get("imp") or int(get_jwt_identity())
    if int(caller) != session.super_admin_id:
        return jsonify({"message": "Not your session."}), 403
    if session.ended_at is None:
        session.ended_at = datetime.utcnow()
        audit("view_as_ended", "user", session.target_user_id, {"session_id": session.id},
              actor_id=session.super_admin_id, actor_role=SUPER_ADMIN)
        db.session.commit()
    return jsonify({"message": "View-as ended."})


@bp.get("/view-as/sessions")
@roles_required(SUPER_ADMIN)
def view_as_sessions():
    query = ImpersonationSession.query.order_by(ImpersonationSession.started_at.desc()).limit(200)
    return jsonify([row.to_dict() for row in query.all()])
