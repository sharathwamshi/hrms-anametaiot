"""Organisation settings owned by the Super Admin, with safe defaults when unset."""
from app.extensions import db

DEFAULTS = {
    "super_admin_max": 3,             # how many active Super Admins may exist at once
    "require_2fa_super_admin": False,  # when true, Super Admins are asked to enrol 2FA
    "login_max_attempts": 5,           # failed sign-ins before the account locks
    "lockout_minutes": 15,             # how long a locked account stays locked
    "view_as_minutes": 60,             # lifetime of a read-only "view as" session
}

LIMITS = {
    "super_admin_max": (1, 10),
    "login_max_attempts": (3, 20),
    "lockout_minutes": (1, 1440),
    "view_as_minutes": (5, 240),
}


def get_setting(key):
    from app.models.admin import OrgSetting
    try:
        row = db.session.get(OrgSetting, key)
    except Exception:
        row = None
    if row is None or row.value is None:
        return DEFAULTS.get(key)
    return row.value


def all_settings():
    return {key: get_setting(key) for key in DEFAULTS}


def validate_setting(key, value):
    if key not in DEFAULTS:
        return None, f"Unknown setting: {key}"
    default = DEFAULTS[key]
    if isinstance(default, bool):
        if not isinstance(value, bool):
            return None, f"{key} must be true or false."
        return value, None
    if isinstance(value, bool) or not isinstance(value, int):
        return None, f"{key} must be a whole number."
    low, high = LIMITS[key]
    if not low <= value <= high:
        return None, f"{key} must be between {low} and {high}."
    return value, None
