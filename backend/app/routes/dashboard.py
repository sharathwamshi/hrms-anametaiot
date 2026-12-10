from datetime import date, datetime, timedelta
from flask import Blueprint, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt

from app.extensions import db
from app.models import (
    User, Attendance, LeaveRequest, JobPosting, Candidate, Payslip,
)
from app.roles import SUPER_ADMIN, MANAGER, HR_OPERATIONS, FINANCE_ACCOUNTS, OPERATIONS, HR_RECRUITER, EMPLOYEE, CONTRACT_EMPLOYEE
from app.utils.official_announcements import dashboard_announcements

bp = Blueprint("dashboard", __name__, url_prefix="/api/dashboard")


@bp.get("/summary")
@jwt_required()
def summary():
    claims = get_jwt()
    role = claims.get("role")
    user_id = int(get_jwt_identity())
    today = date.today()

    data = {"role": role, "today": today.isoformat()}

    if role in (HR_OPERATIONS, SUPER_ADMIN):
        data["headcount"] = User.query.filter_by(is_active=True).count()
        data["present_today"] = Attendance.query.filter_by(work_date=today, status="present").count()
        data["pending_leave_requests"] = LeaveRequest.query.filter_by(status="pending").count()
        data["open_positions"] = JobPosting.query.filter_by(status="open").count()

    elif role == MANAGER:
        report_ids = [u.id for u in User.query.filter_by(manager_id=user_id).all()]
        data["team_size"] = len(report_ids)
        data["team_present_today"] = Attendance.query.filter(
            Attendance.user_id.in_(report_ids), Attendance.work_date == today, Attendance.status == "present"
        ).count()
        data["pending_approvals"] = LeaveRequest.query.filter(
            LeaveRequest.user_id.in_(report_ids), LeaveRequest.status == "pending"
        ).count()

    elif role == FINANCE_ACCOUNTS:
        data["payslips_this_month"] = Payslip.query.filter_by(
            month=today.month, year=today.year
        ).count()
        data["pending_payout"] = Payslip.query.filter_by(status="processed").count()

    elif role == HR_RECRUITER:
        data["open_positions"] = JobPosting.query.filter_by(status="open").count()
        data["active_candidates"] = Candidate.query.filter(
            Candidate.stage.notin_(["hired", "rejected"])
        ).count()
        data["hired_this_month"] = Candidate.query.filter(
            Candidate.stage == "hired",
            db.extract("month", Candidate.created_at) == today.month,
        ).count()
        data["candidates_added_today"] = Candidate.query.filter(
            Candidate.added_by == user_id,
            db.func.date(Candidate.created_at) == today,
        ).count()

        # Per-day count of candidates THIS recruiter added, last 7 days —
        # backs a small daily-activity bar chart on their dashboard.
        week_start = today - timedelta(days=6)
        week_rows = Candidate.query.filter(
            Candidate.added_by == user_id,
            Candidate.created_at >= datetime.combine(week_start, datetime.min.time()),
        ).all()
        day_counts = {(week_start + timedelta(days=i)).isoformat(): 0 for i in range(7)}
        for c in week_rows:
            d = c.created_at.date().isoformat()
            if d in day_counts:
                day_counts[d] += 1
        data["candidates_by_day"] = [{"date": d, "count": n} for d, n in sorted(day_counts.items())]

        # Quick-glance: this recruiter's own candidates whose stage changed
        # most recently, and their own candidates still awaiting verification.
        from app.models import CandidateAuditLog
        recent_logs = (
            CandidateAuditLog.query.join(Candidate, CandidateAuditLog.candidate_id == Candidate.id)
            .filter(Candidate.added_by == user_id, CandidateAuditLog.action == "stage_changed")
            .order_by(CandidateAuditLog.created_at.desc())
            .limit(5)
            .all()
        )
        recent = []
        for log in recent_logs:
            cand = Candidate.query.get(log.candidate_id)
            if not cand:
                continue
            recent.append({
                "candidate_id": cand.id, "candidate_name": cand.full_name,
                "stage": cand.stage, "detail": log.detail, "changed_at": log.created_at.isoformat(),
            })
        data["recent_stage_changes"] = recent
        data["pending_verification_count"] = Candidate.query.filter_by(
            added_by=user_id, verification_status="unverified"
        ).count()

    elif role == OPERATIONS:
        data["headcount"] = User.query.filter_by(is_active=True).count()
        data["present_today"] = Attendance.query.filter_by(work_date=today, status="present").count()

    elif role == CONTRACT_EMPLOYEE:
        # No attendance or leave for contract users: show pay, insurance and their exit request.
        from app.models import ContractExitRequest, InsurancePolicy
        latest = (Payslip.query.filter(Payslip.user_id == user_id, Payslip.status.in_(("published", "updated", "paid")))
                  .order_by(Payslip.year.desc(), Payslip.month.desc()).first())
        data["latest_payslip"] = {
            "id": latest.id, "month": latest.month, "year": latest.year,
            "net_pay": latest.net_pay, "status": latest.status,
        } if latest else None
        data["published_payslips"] = Payslip.query.filter(
            Payslip.user_id == user_id, Payslip.status.in_(("published", "updated", "paid"))).count()
        data["active_insurance_policies"] = InsurancePolicy.query.filter_by(employee_id=user_id, status="active").count()
        exit_request = (ContractExitRequest.query.filter_by(user_id=user_id)
                        .order_by(ContractExitRequest.created_at.desc()).first())
        data["exit_request"] = exit_request.to_dict() if exit_request and exit_request.status in ("pending", "approved") else None

    else:  # EMPLOYEE
        my_record = Attendance.query.filter_by(user_id=user_id, work_date=today).first()
        data["clocked_in"] = bool(my_record and my_record.clock_in and not my_record.clock_out)
        pending = LeaveRequest.query.filter_by(user_id=user_id, status="pending").count()
        data["pending_leave_requests"] = pending

    data["recent_announcements"] = dashboard_announcements(
        db.session.get(User, user_id),
        limit=2,
    )
    return jsonify(data)


@bp.get("/recruiter-performance/<int:recruiter_id>")
@jwt_required()
def recruiter_performance(recruiter_id):
    """Combines recruitment activity (from the candidate audit trail) with the
    recruiter's existing attendance record — Section 19 of the Recruiter
    Specification. Visible to Manager and Admin only."""
    from app.models import CandidateAuditLog, Candidate, User as UserModel
    claims = get_jwt()
    role = claims.get("role")
    if role not in (MANAGER, HR_OPERATIONS, SUPER_ADMIN):
        return jsonify({"message": "You do not have permission to view this."}), 403

    recruiter = UserModel.query.get_or_404(recruiter_id)
    today = date.today()
    month_start = today.replace(day=1)

    candidates_added = Candidate.query.filter_by(added_by=recruiter_id).count()
    interviews_scheduled = CandidateAuditLog.query.filter_by(
        actor_id=recruiter_id, action="interview_scheduled"
    ).count()
    verifications_done = CandidateAuditLog.query.filter_by(
        actor_id=recruiter_id, action="verified"
    ).count()
    hired_count = Candidate.query.filter_by(added_by=recruiter_id, stage="hired").count()
    conversion_rate = round((hired_count / candidates_added) * 100, 1) if candidates_added else 0

    attendance_this_month = Attendance.query.filter(
        Attendance.user_id == recruiter_id,
        Attendance.work_date >= month_start,
        Attendance.status.in_(["present", "half_day", "regularized"]),
    ).count()

    return jsonify({
        "recruiter": recruiter.to_dict(),
        "candidates_added": candidates_added,
        "interviews_scheduled": interviews_scheduled,
        "verifications_done": verifications_done,
        "hired_count": hired_count,
        "conversion_rate_pct": conversion_rate,
        "attendance_present_days_this_month": attendance_this_month,
    })
