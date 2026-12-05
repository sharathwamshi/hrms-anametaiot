from functools import wraps
from flask import jsonify
from flask_jwt_extended import get_jwt, verify_jwt_in_request


def roles_required(*allowed_roles):
    """Restrict a route to a set of roles. Use with @jwt_required() already
    applied, or call verify_jwt_in_request() internally (done here)."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            claims = get_jwt()
            role = claims.get("role")
            # Super Admin passes every role gate; read-only "view as" sessions
            # carry the viewed person's role instead, so they are scoped normally.
            if role not in allowed_roles and role != "super_admin":
                return jsonify({"message": "You do not have permission to perform this action."}), 403
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def any_authenticated(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        verify_jwt_in_request()
        return fn(*args, **kwargs)

    return wrapper


def role_in(role, *roles):
    """Inline equivalent of roles_required: True when role is listed or is Super Admin."""
    return role == "super_admin" or role in roles
