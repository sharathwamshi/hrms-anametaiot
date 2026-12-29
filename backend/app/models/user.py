from datetime import datetime
from app.extensions import db, bcrypt


class Department(db.Model):
    __tablename__ = "departments"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    employees = db.relationship("User", back_populates="department")

    def to_dict(self):
        return {"id": self.id, "name": self.name}


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    employee_code = db.Column(db.String(20), unique=True, nullable=False)
    full_name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    phone = db.Column(db.String(20))
    password_hash = db.Column(db.String(255), nullable=False)
    date_of_birth = db.Column(db.Date, nullable=True)
    gender = db.Column(db.String(30), nullable=True)
    blood_group = db.Column(db.String(10), nullable=True)
    marital_status = db.Column(db.String(30), nullable=True)
    residential_address = db.Column(db.Text, nullable=True)
    permanent_address = db.Column(db.Text, nullable=True)
    emergency_contact_name = db.Column(db.String(150), nullable=True)
    emergency_contact_relationship = db.Column(db.String(100), nullable=True)
    emergency_contact_phone = db.Column(db.String(30), nullable=True)
    uan = db.Column(db.String(12), nullable=True)
    bank_account_name = db.Column(db.String(150), nullable=True)
    bank_account_number = db.Column(db.String(40), nullable=True)
    ifsc_code = db.Column(db.String(11), nullable=True)
    pan = db.Column(db.String(20), nullable=True)
    location = db.Column(db.String(120), nullable=True)

    role = db.Column(db.String(30), nullable=False)  # see app/roles.py
    employee_category = db.Column(db.String(20), nullable=True)
    company_name = db.Column(
        db.String(150), nullable=False,
        default="Acknowledger First Pvt Ltd",
        server_default="Acknowledger First Pvt Ltd",
    )
    designation = db.Column(db.String(120))
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"))
    department = db.relationship("Department", back_populates="employees")

    manager_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    manager = db.relationship("User", remote_side=[id], foreign_keys=[manager_id], backref="direct_reports")

    date_of_joining = db.Column(db.Date)
    work_shift = db.Column(db.String(20), nullable=True)
    work_shift_buffer_minutes = db.Column(db.Integer, nullable=True)
    avatar_url = db.Column(db.String(255))
    is_active = db.Column(db.Boolean, default=True)

    employment_status = db.Column(db.String(30), nullable=False, default="active", server_default="active")
    resignation_requested_at = db.Column(db.DateTime, nullable=True)
    resignation_reviewed_at = db.Column(db.DateTime, nullable=True)
    resignation_reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    resignation_decision = db.Column(db.String(20), nullable=True)
    notice_period_days = db.Column(db.Integer, nullable=True)
    last_working_day = db.Column(db.Date, nullable=True)
    resignation_withdrawn_at = db.Column(db.DateTime, nullable=True)
    left_company_at = db.Column(db.Date, nullable=True)

    # Removal audit trail. People are never hard-deleted (payslips, attendance, leave,
    # placements and 40+ other records point at them and must be kept), so "removing" a
    # person deactivates them and records who did it, when, and why.
    removed_at = db.Column(db.DateTime, nullable=True)
    removed_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    removal_reason = db.Column(db.String(255), nullable=True)
    # When true, this person's clock-in/out is REFUSED unless their phone reports a position inside
    # an active office geofence. Set by their manager (or HR Operations / Super Admin).
    restrict_to_office = db.Column(db.Boolean, nullable=False, default=False, server_default=db.text("0"))
    restrict_set_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    restrict_set_at = db.Column(db.DateTime, nullable=True)
    remover = db.relationship("User", remote_side=[id], foreign_keys=[removed_by])
    resignation_reviewer = db.relationship("User", remote_side=[id], foreign_keys=[resignation_reviewed_by])

    # --- Recruiter-specific policy fields (meaningful only when role == hr_recruiter) ---
    self_verify_rights = db.Column(db.Boolean, default=False)
    self_verify_granted_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    revalidation_interval_days = db.Column(db.Integer, default=60)  # set by the recruiter's Manager

    # --- Account security (Super Admin console) ---
    # Bumped to revoke every token issued before (role change, force sign-out, reset).
    token_version = db.Column(db.Integer, nullable=False, default=0, server_default=db.text("0"))
    last_login_at = db.Column(db.DateTime, nullable=True)
    failed_login_count = db.Column(db.Integer, nullable=False, default=0, server_default=db.text("0"))
    locked_until = db.Column(db.DateTime, nullable=True)
    totp_secret = db.Column(db.String(64), nullable=True)
    totp_enabled = db.Column(db.Boolean, nullable=False, default=False, server_default=db.text("0"))

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def set_password(self, raw_password):
        self.password_hash = bcrypt.generate_password_hash(raw_password).decode("utf-8")

    def check_password(self, raw_password):
        return bcrypt.check_password_hash(self.password_hash, raw_password)

    def to_dict(self, include_sensitive=False):
        data = {
            "id": self.id,
            "employee_code": self.employee_code,
            "full_name": self.full_name,
            "email": self.email,
            "phone": self.phone,
            "role": self.role,
            "company_name": self.company_name,
            "employee_category": self.employee_category,
            "designation": self.designation,
            "department": self.department.name if self.department else None,
            "department_id": self.department_id,
            "manager_id": self.manager_id,
            "manager_name": self.manager.full_name if self.manager else None,
            "date_of_joining": self.date_of_joining.isoformat() if self.date_of_joining else None,
            "work_shift": self.work_shift,
            "work_shift_buffer_minutes": self.work_shift_buffer_minutes,
            "avatar_url": self.avatar_url,
            "is_active": self.is_active,
            "employment_status": self.employment_status or "active",
            "resignation_requested_at": self.resignation_requested_at.isoformat() + "Z" if self.resignation_requested_at else None,
            "resignation_reviewed_at": self.resignation_reviewed_at.isoformat() + "Z" if self.resignation_reviewed_at else None,
            "resignation_reviewed_by": self.resignation_reviewed_by,
            "resignation_reviewed_by_name": self.resignation_reviewer.full_name if self.resignation_reviewer else None,
            "resignation_decision": self.resignation_decision,
            "notice_period_days": self.notice_period_days,
            "last_working_day": self.last_working_day.isoformat() if self.last_working_day else None,
            "resignation_withdrawn_at": self.resignation_withdrawn_at.isoformat() + "Z" if self.resignation_withdrawn_at else None,
            "left_company_at": self.left_company_at.isoformat() if self.left_company_at else None,
            "restrict_to_office": bool(self.restrict_to_office),
            "removed_at": self.removed_at.isoformat() + "Z" if self.removed_at else None,
            "removed_by": self.removed_by,
            "removed_by_name": self.remover.full_name if self.remover else None,
            "removal_reason": self.removal_reason,
            "self_verify_rights": self.self_verify_rights,
            "revalidation_interval_days": self.revalidation_interval_days,
        }
        return data

    def personal_profile_dict(self):
        return {
            "id": self.id,
            "full_name": self.full_name,
            "email": self.email,
            "phone": self.phone,
            "date_of_birth": self.date_of_birth.isoformat() if self.date_of_birth else None,
            "gender": self.gender,
            "blood_group": self.blood_group,
            "marital_status": self.marital_status,
            "residential_address": self.residential_address,
            "permanent_address": self.permanent_address,
            "emergency_contact_name": self.emergency_contact_name,
            "emergency_contact_relationship": self.emergency_contact_relationship,
            "emergency_contact_phone": self.emergency_contact_phone,
            "location": self.location,
            "pan": self.pan,
            "bank_account_name": self.bank_account_name,
            "bank_account_number": self.bank_account_number,
            "ifsc_code": self.ifsc_code,
        }
