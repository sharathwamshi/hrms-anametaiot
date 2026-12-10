"""End-of-engagement requests from contract users (they don't use the employee
resignation workflow: no notice buy-back, leave settlement or multi-stage routing)."""
from datetime import datetime

from app.extensions import db


class ContractExitRequest(db.Model):
    __tablename__ = "contract_exit_requests"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    last_working_date = db.Column(db.Date, nullable=False)
    reason = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending")  # pending | approved | rejected | withdrawn
    approver_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)  # assigned manager, if any
    decided_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    decided_at = db.Column(db.DateTime, nullable=True)
    decision_comment = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship("User", foreign_keys=[user_id])
    approver = db.relationship("User", foreign_keys=[approver_id])
    decider = db.relationship("User", foreign_keys=[decided_by])

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "employee_name": self.user.full_name if self.user else None,
            "employee_code": self.user.employee_code if self.user else None,
            "company_name": self.user.company_name if self.user else None,
            "last_working_date": self.last_working_date.isoformat() if self.last_working_date else None,
            "reason": self.reason,
            "status": self.status,
            "approver_id": self.approver_id,
            "approver_name": self.approver.full_name if self.approver else None,
            "decided_by": self.decided_by,
            "decided_by_name": self.decider.full_name if self.decider else None,
            "decided_at": self.decided_at.isoformat() if self.decided_at else None,
            "decision_comment": self.decision_comment,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
