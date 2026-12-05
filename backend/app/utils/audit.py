from app.extensions import db
from app.models import CandidateAuditLog


def log_action(candidate_id, action, actor_id=None, detail=None):
    """Append one entry to a candidate's audit trail. Call this from every route
    that changes candidate state, so the trail in Section 14/17 of the spec stays
    complete without relying on anyone remembering to log it manually."""
    entry = CandidateAuditLog(
        candidate_id=candidate_id, action=action, actor_id=actor_id, detail=detail
    )
    db.session.add(entry)
    return entry


# ---------------------------------------------------------------------------
# Organisation-wide audit trail (Super Admin console)
# ---------------------------------------------------------------------------
SENSITIVE_KEYS = ("password", "secret", "otp", "token", "totp", "bank_account", "pan", "uan", "credential")


def scrub(value, depth=0):
    """Copy of a request payload that is safe to store: secrets masked, long text cut."""
    if depth > 3:
        return "…"
    if isinstance(value, dict):
        out = {}
        for key, item in list(value.items())[:60]:
            if any(marker in str(key).lower() for marker in SENSITIVE_KEYS):
                out[key] = "***"
            else:
                out[key] = scrub(item, depth + 1)
        return out
    if isinstance(value, list):
        return [scrub(item, depth + 1) for item in value[:25]]
    if isinstance(value, str) and len(value) > 300:
        return value[:300] + "…"
    return value


def _request_context():
    try:
        from flask import request
        forwarded = request.headers.get("X-Forwarded-For", "")
        ip = forwarded.split(",")[0].strip() if forwarded else request.remote_addr
        return {
            "ip": (ip or "")[:64] or None,
            "user_agent": (request.headers.get("User-Agent") or "")[:255] or None,
            "method": request.method,
            "path": request.path[:255],
        }
    except RuntimeError:
        return {}


def _jwt_actor():
    try:
        from flask_jwt_extended import get_jwt, verify_jwt_in_request
        verify_jwt_in_request(optional=True)
        claims = get_jwt() or {}
        sub = claims.get("sub")
        return (int(sub) if sub else None), claims.get("role"), claims.get("imp")
    except Exception:
        return None, None, None


def audit(action, entity_type=None, entity_id=None, detail=None, actor_id=None,
          actor_role=None, status_code=None):
    """Add one AuditLog row to the current session (the caller commits)."""
    from app.models.admin import AuditLog
    jwt_actor, jwt_role, impersonator = _jwt_actor()
    ctx = _request_context()
    entry = AuditLog(
        actor_id=actor_id if actor_id is not None else jwt_actor,
        actor_role=actor_role or jwt_role,
        impersonator_id=impersonator,
        action=action[:80],
        method=ctx.get("method"),
        path=ctx.get("path"),
        status_code=status_code,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        detail=scrub(detail) if detail is not None else None,
        ip=ctx.get("ip"),
        user_agent=ctx.get("user_agent"),
    )
    db.session.add(entry)
    return entry
