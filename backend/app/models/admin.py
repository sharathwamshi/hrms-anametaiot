"""Super Admin console: organisation-wide audit trail, settings and "view as" sessions."""
from datetime import datetime

from app.extensions import db


class AuditLog(db.Model):
    """One row per sensitive action anywhere in the platform. Written by
    app.utils.audit.audit() and by the request hook in app/__init__.py.
    Append-only from the application (there is no update/delete route)."""
    __tablename__ = "audit_logs"
    __table_args__ = (
        db.Index("ix_audit_logs_created_at", "created_at"),
        db.Index("ix_audit_logs_actor", "actor_id", "created_at"),
        db.Index("ix_audit_logs_action", "action"),
        db.Index("ix_audit_logs_entity", "entity_type", "entity_id"),
    )

    id = db.Column(db.Integer, primary_key=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    actor_role = db.Column(db.String(30), nullable=True)
    impersonator_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    action = db.Column(db.String(80), nullable=False)
    method = db.Column(db.String(10), nullable=True)
    path = db.Column(db.String(255), nullable=True)
    status_code = db.Column(db.Integer, nullable=True)
    entity_type = db.Column(db.String(60), nullable=True)
    entity_id = db.Column(db.String(60), nullable=True)
    detail = db.Column(db.JSON, nullable=True)
    ip = db.Column(db.String(64), nullable=True)
    user_agent = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    actor = db.relationship("User", foreign_keys=[actor_id])

    def to_dict(self):
        return {
            "id": self.id,
            "actor_id": self.actor_id,
            "actor_name": self.actor.full_name if self.actor else None,
            "actor_code": self.actor.employee_code if self.actor else None,
            "actor_role": self.actor_role,
            "impersonator_id": self.impersonator_id,
            "action": self.action,
            "method": self.method,
            "path": self.path,
            "status_code": self.status_code,
            "entity_type": self.entity_type,
            "entity_id": self.entity_id,
            "detail": self.detail,
            "ip": self.ip,
            "user_agent": self.user_agent,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class OrgSetting(db.Model):
    """Key/value organisation settings owned by the Super Admin."""
    __tablename__ = "org_settings"

    key = db.Column(db.String(80), primary_key=True)
    value = db.Column(db.JSON, nullable=True)
    updated_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ImpersonationSession(db.Model):
    """A read-only "view as" session started by a Super Admin."""
    __tablename__ = "impersonation_sessions"

    id = db.Column(db.Integer, primary_key=True)
    super_admin_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    target_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    reason = db.Column(db.String(255), nullable=True)
    started_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    ended_at = db.Column(db.DateTime, nullable=True)
    ip = db.Column(db.String(64), nullable=True)

    super_admin = db.relationship("User", foreign_keys=[super_admin_id])
    target = db.relationship("User", foreign_keys=[target_user_id])

    def to_dict(self):
        return {
            "id": self.id,
            "super_admin_id": self.super_admin_id,
            "super_admin_name": self.super_admin.full_name if self.super_admin else None,
            "target_user_id": self.target_user_id,
            "target_name": self.target.full_name if self.target else None,
            "target_role": self.target.role if self.target else None,
            "reason": self.reason,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
            "ip": self.ip,
        }
