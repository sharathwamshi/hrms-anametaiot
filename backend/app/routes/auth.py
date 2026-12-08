from datetime import date, datetime, timedelta
from flask import Blueprint, request, jsonify
from flask_jwt_extended import create_access_token, create_refresh_token, jwt_required, get_jwt_identity, get_jwt

from app.extensions import db
from app.models import User
from app.roles import ROLE_LABELS, ROLES_WITH_CLOCK_IN_OUT, SUPER_ADMIN
from app.utils.audit import audit
from app.utils.org_settings import get_setting
from app.utils import totp

bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def token_claims(user):
    """Claims carried by every token. "tv" lets a Super Admin revoke all of a
    person's sessions at once by bumping users.token_version."""
    return {
        "role": user.role,
        "name": user.full_name,
        "employee_code": user.employee_code,
        "tv": user.token_version or 0,
    }


def _security_flags(user):
    return {
        "totp_enabled": bool(user.totp_enabled),
        "must_enroll_2fa": bool(
            user.role == SUPER_ADMIN and not user.totp_enabled and get_setting("require_2fa_super_admin")
        ),
    }


@bp.post("/login")
def login():
    payload = request.get_json(silent=True) or {}
    email = (payload.get("email") or "").strip().lower()
    password = payload.get("password") or ""

    if not email or not password:
        return jsonify({"message": "Email and password are required."}), 400

    user = User.query.filter_by(email=email).first()
    now = datetime.utcnow()

    if user and user.locked_until and user.locked_until > now:
        minutes = max(1, int((user.locked_until - now).total_seconds() // 60) + 1)
        audit("login_blocked_locked", "user", user.id, {"email": email}, actor_id=user.id, actor_role=user.role, status_code=423)
        db.session.commit()
        return jsonify({
            "message": f"This account is locked after too many failed sign-ins. Try again in {minutes} minute(s) or ask a Super Admin to unlock it.",
            "locked": True,
        }), 423

    if not user or not user.check_password(password):
        if user:
            user.failed_login_count = (user.failed_login_count or 0) + 1
            if user.failed_login_count >= int(get_setting("login_max_attempts")):
                user.locked_until = now + timedelta(minutes=int(get_setting("lockout_minutes")))
                user.failed_login_count = 0
                audit("account_locked", "user", user.id, {"email": email}, actor_id=user.id, actor_role=user.role, status_code=401)
        audit("login_failed", "user", user.id if user else None, {"email": email},
              actor_id=user.id if user else None, actor_role=user.role if user else None, status_code=401)
        db.session.commit()
        return jsonify({"message": "Invalid email or password."}), 401
    if not user.is_active:
        return jsonify({"message": "This account has been deactivated. Contact HR Operations."}), 403

    if user.totp_enabled:
        otp = payload.get("otp")
        if not otp:
            return jsonify({"message": "Enter the 6-digit code from your authenticator app.", "totp_required": True}), 401
        if not totp.verify(user.totp_secret, otp):
            user.failed_login_count = (user.failed_login_count or 0) + 1
            audit("login_failed_2fa", "user", user.id, None, actor_id=user.id, actor_role=user.role, status_code=401)
            db.session.commit()
            return jsonify({"message": "That authenticator code is not valid. Try the latest code.", "totp_required": True}), 401

    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    audit("login", "user", user.id, None, actor_id=user.id, actor_role=user.role, status_code=200)
    db.session.commit()

    claims = token_claims(user)
    token = create_access_token(identity=str(user.id), additional_claims=claims)
    # The refresh token is what lets the mobile app stay signed in across days
    # without asking for a password again — it's long-lived (30 days) and only
    # good for getting a new access token at /auth/refresh, nothing else.
    refresh_token = create_refresh_token(identity=str(user.id), additional_claims=claims)

    return jsonify(
        {
            "access_token": token,
            "refresh_token": refresh_token,
            "user": user.to_dict(),
            "role_label": ROLE_LABELS.get(user.role, user.role),
            "has_clock_in_out": user.role in ROLES_WITH_CLOCK_IN_OUT,
            **_security_flags(user),
        }
    )


@bp.post("/refresh")
@jwt_required(refresh=True)
def refresh():
    """Mobile app calls this with the refresh token when an access token
    expires, instead of asking the person to log in again. Re-checks
    is_active so a deactivated account can't refresh its way back in."""
    user_id = get_jwt_identity()
    user = User.query.get(user_id)
    if not user or not user.is_active:
        return jsonify({"message": "This account is no longer active."}), 403
    if int(get_jwt().get("tv", 0) or 0) != int(user.token_version or 0):
        return jsonify({"message": "This session was signed out. Please sign in again."}), 401
    token = create_access_token(identity=str(user.id), additional_claims=token_claims(user))
    return jsonify({"access_token": token})


@bp.get("/me")
@jwt_required()
def me():
    user_id = get_jwt_identity()
    user = User.query.get_or_404(user_id)
    claims = get_jwt()
    return jsonify(
        {
            "user": user.to_dict(),
            "role_label": ROLE_LABELS.get(claims.get("role"), claims.get("role")),
            "has_clock_in_out": user.role in ROLES_WITH_CLOCK_IN_OUT,
            "view_as": bool(claims.get("ro")),
            **_security_flags(user),
        }
    )


@bp.post("/change-password")
@jwt_required()
def change_password():
    user_id = get_jwt_identity()
    user = User.query.get_or_404(user_id)
    payload = request.get_json(silent=True) or {}
    current_password = payload.get("current_password") or ""
    new_password = payload.get("new_password") or ""

    if not user.check_password(current_password):
        return jsonify({"message": "Current password is incorrect."}), 400
    if len(new_password) < 8:
        return jsonify({"message": "New password must be at least 8 characters."}), 400

    user.set_password(new_password)
    audit("password_changed", "user", user.id)
    db.session.commit()
    return jsonify({"message": "Password updated successfully."})


# ---------------------------------------------------------------------------
# Two-factor sign-in (authenticator app). Required for Super Admin when the
# "require_2fa_super_admin" setting is on; available to everyone.
# ---------------------------------------------------------------------------

@bp.post("/2fa/setup")
@jwt_required()
def two_factor_setup():
    if get_jwt().get("ro"):
        return jsonify({"message": "Not available in a read-only view."}), 403
    user = User.query.get_or_404(int(get_jwt_identity()))
    if user.totp_enabled:
        return jsonify({"message": "Two-factor sign-in is already on. Turn it off first to re-enrol."}), 409
    user.totp_secret = totp.new_secret()
    db.session.commit()
    return jsonify({
        "secret": user.totp_secret,
        "otpauth_uri": totp.provisioning_uri(user.totp_secret, user.email),
    })


@bp.post("/2fa/enable")
@jwt_required()
def two_factor_enable():
    user = User.query.get_or_404(int(get_jwt_identity()))
    code = (request.get_json(silent=True) or {}).get("otp")
    if not user.totp_secret:
        return jsonify({"message": "Start the setup first."}), 400
    if not totp.verify(user.totp_secret, code):
        return jsonify({"message": "That code is not valid. Check the time on your phone and try the latest code."}), 400
    user.totp_enabled = True
    audit("2fa_enabled", "user", user.id)
    db.session.commit()
    return jsonify({"message": "Two-factor sign-in is now on.", "totp_enabled": True})


@bp.post("/2fa/disable")
@jwt_required()
def two_factor_disable():
    user = User.query.get_or_404(int(get_jwt_identity()))
    payload = request.get_json(silent=True) or {}
    if not user.check_password(payload.get("password") or ""):
        return jsonify({"message": "Your password is incorrect."}), 400
    if user.totp_enabled and not totp.verify(user.totp_secret, payload.get("otp")):
        return jsonify({"message": "That authenticator code is not valid."}), 400
    if user.role == SUPER_ADMIN and get_setting("require_2fa_super_admin"):
        return jsonify({"message": "Two-factor sign-in is required for Super Admins in this organisation."}), 409
    user.totp_enabled = False
    user.totp_secret = None
    audit("2fa_disabled", "user", user.id)
    db.session.commit()
    return jsonify({"message": "Two-factor sign-in is now off.", "totp_enabled": False})
