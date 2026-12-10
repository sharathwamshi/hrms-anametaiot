"""End-of-engagement requests for contract users (/api/contract-exit).

Contract users don't use the employee resignation workflow (no notice buy-back,
leave settlement or multi-stage routing). They send a last working date and a
reason; their assigned Manager — or HR Operations / Super Admin — approves or
rejects it. Approval does not deactivate the account: HR removes the person
from Employees on or after the last working date, as today.

employment_status follows the request so the Employees filters stay accurate:
pending → "resignation_pending", approved → "notice_period",
rejected / withdrawn → back to "active".
"""
from datetime import date, datetime

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, jwt_required

from app.extensions import db
from app.models import ContractExitRequest, User
from app.roles import CONTRACT_EMPLOYEE, CONTRACT_EXIT_APPROVER_ROLES, MANAGER, HR_OPERATIONS, SUPER_ADMIN
from app.utils.company_time import company_today
from app.utils.security import roles_required

bp = Blueprint("contract_exit", __name__, url_prefix="/api/contract-exit")


def _me():
    return db.session.get(User, int(get_jwt_identity()))


def _notify(user_ids, title, body):
    try:
        from app.utils.push import send_push
        send_push([uid for uid in user_ids if uid], title, body, {"type": "contract_exit"})
    except Exception:  # notifications never block the request
        pass


def _can_decide(actor, request_row):
    if actor is None or request_row.user_id == actor.id:
        return False
    if actor.role in (HR_OPERATIONS, SUPER_ADMIN):
        return True
    return actor.role == MANAGER and request_row.user and request_row.user.manager_id == actor.id


@bp.get("/mine")
@jwt_required()
def my_requests():
    me = _me()
    rows = ContractExitRequest.query.filter_by(user_id=me.id).order_by(ContractExitRequest.created_at.desc()).all()
    return jsonify({
        "is_contract": me.role == CONTRACT_EMPLOYEE,
        "manager_name": me.manager.full_name if me.manager else None,
        "today": company_today().isoformat(),
        "requests": [r.to_dict() for r in rows],
    })


@bp.post("")
@jwt_required()
def submit_request():
    me = _me()
    if me is None or me.role != CONTRACT_EMPLOYEE:
        return jsonify({"message": "End-of-engagement requests are for contract users. Employees use Resignation."}), 403
    if get_jwt().get("ro"):
        return jsonify({"message": "Not available in a read-only view."}), 403
    if not me.is_active:
        return jsonify({"message": "Your account is inactive."}), 403
    if ContractExitRequest.query.filter_by(user_id=me.id, status="pending").first():
        return jsonify({"message": "You already have a pending end-of-engagement request."}), 409
    if ContractExitRequest.query.filter_by(user_id=me.id, status="approved").first():
        return jsonify({"message": "Your end-of-engagement request is already approved."}), 409
    payload = request.get_json(silent=True) or {}
    try:
        last_day = date.fromisoformat(str(payload.get("last_working_date") or ""))
    except ValueError:
        return jsonify({"message": "Choose your last working date."}), 400
    if last_day < company_today():
        return jsonify({"message": "The last working date can't be in the past."}), 400
    reason = (payload.get("reason") or "").strip()
    if len(reason) < 3:
        return jsonify({"message": "Add a short reason."}), 400
    if len(reason) > 2000:
        return jsonify({"message": "The reason must be 2,000 characters or fewer."}), 400
    manager = me.manager if me.manager and me.manager.is_active and me.manager.role == MANAGER else None
    row = ContractExitRequest(
        user_id=me.id, last_working_date=last_day, reason=reason, status="pending",
        approver_id=manager.id if manager else None,
    )
    db.session.add(row)
    me.employment_status = "resignation_pending"
    db.session.commit()
    if manager:
        _notify([manager.id], "End-of-engagement request", f"{me.full_name} asked to end their engagement on {last_day.isoformat()}.")
    else:
        hr_ids = [u.id for u in User.query.filter(User.role == HR_OPERATIONS, User.is_active.is_(True)).all()]
        _notify(hr_ids, "End-of-engagement request", f"{me.full_name} asked to end their engagement on {last_day.isoformat()}.")
    return jsonify(row.to_dict()), 201


@bp.post("/<int:request_id>/withdraw")
@jwt_required()
def withdraw_request(request_id):
    me = _me()
    row = ContractExitRequest.query.get_or_404(request_id)
    if row.user_id != me.id:
        return jsonify({"message": "This is not your request."}), 403
    if row.status != "pending":
        return jsonify({"message": f"This request is already {row.status}."}), 409
    row.status = "withdrawn"
    row.decided_at = datetime.utcnow()
    if me.employment_status == "resignation_pending":
        me.employment_status = "active"
    db.session.commit()
    return jsonify(row.to_dict())


@bp.get("/queue")
@roles_required(*CONTRACT_EXIT_APPROVER_ROLES)
def queue():
    me = _me()
    status = request.args.get("status", "pending")
    query = ContractExitRequest.query.join(User, User.id == ContractExitRequest.user_id)
    if status != "all":
        query = query.filter(ContractExitRequest.status == status)
    if me.role == MANAGER:
        query = query.filter(User.manager_id == me.id)
    rows = query.order_by(ContractExitRequest.created_at.desc()).all()
    return jsonify([r.to_dict() for r in rows])


@bp.post("/<int:request_id>/decision")
@roles_required(*CONTRACT_EXIT_APPROVER_ROLES)
def decide(request_id):
    me = _me()
    row = ContractExitRequest.query.get_or_404(request_id)
    if not _can_decide(me, row):
        return jsonify({"message": "You can't decide this request."}), 403
    if row.status != "pending":
        return jsonify({"message": f"This request is already {row.status}."}), 409
    payload = request.get_json(silent=True) or {}
    decision = payload.get("decision")
    if decision not in ("approved", "rejected"):
        return jsonify({"message": "Choose approve or reject."}), 400
    comment = (payload.get("comment") or "").strip()[:500] or None
    if decision == "rejected" and not comment:
        return jsonify({"message": "Add a reason for rejecting."}), 400
    row.status = decision
    row.decided_by = me.id
    row.decided_at = datetime.utcnow()
    row.decision_comment = comment
    if row.user:
        row.user.employment_status = "notice_period" if decision == "approved" else "active"
    db.session.commit()
    _notify([row.user_id], "End-of-engagement request " + decision,
            f"Your request to end on {row.last_working_date.isoformat()} was {decision}.")
    return jsonify(row.to_dict())
