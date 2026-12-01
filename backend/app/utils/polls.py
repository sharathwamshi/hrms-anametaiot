from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.extensions import db
from app.models import Poll, PollVote


IST = ZoneInfo("Asia/Kolkata")


def poll_now_utc():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def parse_poll_datetime(value, field_name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a valid date and time.")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"{field_name} must be a valid date and time.") from error
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=IST)
    return parsed.astimezone(timezone.utc).replace(tzinfo=None)


def poll_status(poll, current=None):
    current = current or poll_now_utc()
    if not poll.is_published:
        if poll.scheduled_publish_at:
            return "scheduled"
        return "draft"
    if poll.manually_closed or (poll.end_at and poll.end_at <= current):
        return "closed"
    if poll.start_at and poll.start_at > current:
        return "upcoming"
    return "active"


def publish_scheduled_polls(current=None):
    current = current or poll_now_utc()
    published = Poll.query.filter(
        Poll.is_published.is_(False),
        Poll.scheduled_publish_at.is_not(None),
        Poll.scheduled_publish_at <= current,
    ).update(
        {
            Poll.is_published: True,
            Poll.published_at: current,
            Poll.scheduled_publish_at: None,
            Poll.updated_at: current,
        },
        synchronize_session=False,
    )
    if published:
        db.session.commit()
    return published


def iso_utc(value):
    return value.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z") if value else None


def serialize_poll(poll, user=None, include_private=False):
    vote = None
    if user is not None:
        vote = PollVote.query.filter_by(
            poll_id=poll.id,
            round_number=poll.current_round,
            user_id=user.id,
        ).first()
    result = {
        "id": poll.id,
        "title": poll.title,
        "description": poll.description or "",
        "start_at": iso_utc(poll.start_at),
        "end_at": iso_utc(poll.end_at),
        "no_expiry": poll.end_at is None,
        "scheduled_publish_at": iso_utc(poll.scheduled_publish_at),
        "current_round": poll.current_round,
        "published_at": iso_utc(poll.published_at),
        "is_published": bool(poll.is_published),
        "status": poll_status(poll),
        "options": [{"id": option.id, "label": option.label} for option in poll.options],
        "has_voted": vote is not None,
        "selected_option_id": vote.option_id if vote else None,
        "comment": vote.comment if vote else None,
    }
    if include_private:
        for option_data, option in zip(result["options"], poll.options):
            option_data["votes"] = PollVote.query.filter_by(
                poll_id=poll.id,
                round_number=poll.current_round,
                option_id=option.id,
            ).count()
        result.update({
            "created_by": poll.created_by,
            "created_at": iso_utc(poll.created_at),
        })
    return result


def dashboard_polls(user, current=None):
    current = current or poll_now_utc()
    publish_scheduled_polls(current)
    polls = Poll.query.filter(
        Poll.is_published.is_(True),
        Poll.manually_closed.is_(False),
        db.or_(Poll.end_at.is_(None), Poll.end_at > current),
    ).order_by(Poll.published_at.desc(), Poll.id.desc()).all()
    return [{
        "id": poll.id,
        "poll_id": poll.id,
        "kind": "poll",
        "title": poll.title,
        "message": (poll.description[:180] + ("…" if len(poll.description) > 180 else ""))
        if poll.description else "Share your response in the company poll.",
        "priority": "normal",
        "status": "active",
        "publish_at": iso_utc(poll.published_at or poll.created_at),
        "created_at": iso_utc(poll.created_at),
        "expires_at": iso_utc(poll.end_at),
        "end_at": iso_utc(poll.end_at),
    } for poll in polls]
