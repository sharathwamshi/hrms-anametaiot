"""Best-effort push notifications via Expo's push service. Expo's service
routes to both APNs and FCM for us, so there's no Firebase project or Apple
push certificate to manage on this backend — just POST the Expo push tokens
registered by the mobile app.

Sending never raises: a push failure must never break the API call it's
attached to (e.g. approving a regularization request still succeeds even if
the push itself fails or Expo's service is unreachable).
"""
import logging
import requests
from flask import current_app
from sqlalchemy.orm import Session

from app.extensions import db
from app.models import AppNotification, AttendanceNotificationSettings, DeviceToken

logger = logging.getLogger(__name__)
EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"

_SETTING_BY_NOTIFICATION_TYPE = {
    "regularization_request": "regularization_enabled",
    "regularization_approved": "regularization_enabled",
    "regularization_rejected": "regularization_enabled",
    "leave_request": "leave_enabled",
    "leave_request_approved": "leave_enabled",
    "leave_request_rejected": "leave_enabled",
    "attendance_corrected": "attendance_updates_enabled",
    "office_restriction": "attendance_updates_enabled",
    "clock_in_reminder": "clock_in_reminder_enabled",
    "manager_missing_alert": "manager_missing_alert_enabled",
    "clock_out_reminder": "clock_out_reminder_enabled",
    "insurance_expiry": "business_alerts_enabled",
    "vendor_agreement_expiry": "business_alerts_enabled",
}


def send_push(user_ids, title, body, data=None):
    """Save an in-app notification and push it to registered devices."""
    if not user_ids:
        return False
    if isinstance(user_ids, int):
        user_ids = [user_ids]
    setting_field = _SETTING_BY_NOTIFICATION_TYPE.get((data or {}).get("type"))
    if setting_field:
        settings = AttendanceNotificationSettings.query.filter_by(id=1).first()
        if settings is not None and not getattr(settings, setting_field):
            logger.info("Notification type %s is disabled by attendance notification settings.", (data or {}).get("type"))
            return False

    try:
        with Session(db.engine) as inbox_session:
            inbox_session.add_all([
                AppNotification(user_id=user_id, title=title[:200], body=body, data=data or {})
                for user_id in set(user_ids)
            ])
            inbox_session.commit()
    except Exception:
        logger.exception("Could not save notification for users %s", user_ids)

    if not current_app.config.get("EXPO_PUSH_ENABLED", True):
        logger.info("Push disabled — saved in-app notification %r for users %s", title, user_ids)
        return False

    tokens = [t.token for t in DeviceToken.query.filter(DeviceToken.user_id.in_(user_ids)).all()]
    if not tokens:
        return False

    messages = [{"to": tok, "title": title, "body": body, "data": data or {}, "sound": "default"} for tok in tokens]
    try:
        response = requests.post(EXPO_PUSH_URL, json=messages, timeout=5,
                                 headers={"Content-Type": "application/json", "Accept": "application/json"})
        if not response.ok:
            logger.error("Push service rejected notification with HTTP %s", response.status_code)
            return False
        tickets = response.json().get("data", [])
        if tickets and any(ticket.get("status") != "ok" for ticket in tickets):
            logger.error("Push service reported a delivery ticket error.")
            return False
        return True
    except Exception:
        logger.exception("Push send failed for users %s", user_ids)
        return False
