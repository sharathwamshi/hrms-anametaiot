from datetime import datetime
from types import SimpleNamespace

from flask import Blueprint, current_app, jsonify, request, send_file
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy.exc import IntegrityError
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import Poll, PollOption, PollRound, PollVote, User
from app.roles import FINANCE_ACCOUNTS, HR_OPERATIONS, MANAGER, SUPER_ADMIN
from app.utils.polls import (
    parse_poll_datetime,
    iso_utc,
    poll_now_utc,
    poll_status,
    publish_scheduled_polls,
    serialize_poll,
)
from app.utils.poll_results_pdf import generate_poll_results_pdf


bp = Blueprint("polls", __name__, url_prefix="/api/polls")
POLL_MANAGERS = {MANAGER, FINANCE_ACCOUNTS, SUPER_ADMIN, HR_OPERATIONS}


def _current_user():
    return db.session.get(User, int(get_jwt_identity()))


def _management_denied(user):
    if user is None:
        return jsonify({"message": "User not found."}), 404
    if user.role not in POLL_MANAGERS:
        return jsonify({"message": "You do not have permission to manage polls."}), 403
    return None


def _poll_or_404(poll_id):
    return Poll.query.filter_by(id=poll_id).first()


def _poll_accepts_votes(poll):
    current = poll_now_utc()
    return (
        poll.is_published
        and (poll.published_at is None or poll.published_at <= current)
        and poll_status(poll, current) == "active"
    )


def _eligible_employee_count():
    return User.query.filter(
        User.is_active.is_(True),
        User.employment_status != "left",
    ).count()


def _round_snapshot(poll, closed_at):
    return PollRound(
        poll_id=poll.id,
        round_number=poll.current_round,
        title=poll.title,
        description=poll.description,
        start_at=poll.start_at,
        end_at=poll.end_at,
        published_at=poll.published_at,
        closed_at=closed_at,
        eligible_employees=_eligible_employee_count(),
        options_snapshot=[
            {"id": option.id, "label": option.label}
            for option in poll.options
        ],
    )


def _selected_round(poll):
    raw_round = request.args.get("round")
    if raw_round is None:
        round_number = poll.current_round
    else:
        try:
            round_number = int(raw_round)
        except ValueError:
            return None, None, (jsonify({"message": "Select a valid poll round."}), 400)
    if round_number < 1 or round_number > poll.current_round:
        return None, None, (jsonify({"message": "Select a valid poll round."}), 400)
    if round_number == poll.current_round:
        return round_number, None, None
    archived = PollRound.query.filter_by(
        poll_id=poll.id,
        round_number=round_number,
    ).first()
    if archived is None:
        return None, None, (jsonify({"message": "Poll round not found."}), 404)
    return round_number, archived, None


def _round_options(poll, archived):
    if archived is not None:
        return archived.options_snapshot or []
    return [{"id": option.id, "label": option.label} for option in poll.options]


def _round_poll_data(poll, user, round_number, archived):
    data = serialize_poll(poll, user, include_private=True)
    if archived is not None:
        data.update({
            "title": archived.title,
            "description": archived.description or "",
            "start_at": iso_utc(archived.start_at),
            "end_at": iso_utc(archived.end_at),
            "published_at": iso_utc(archived.published_at),
            "status": "closed",
            "options": archived.options_snapshot or [],
            "no_expiry": archived.end_at is None,
        })
    data["round_number"] = round_number
    data["current_round"] = poll.current_round
    return data


def _available_rounds(poll):
    archived_rounds = PollRound.query.filter_by(poll_id=poll.id).order_by(
        PollRound.round_number.asc(),
    ).all()
    rounds = [{
        "round_number": item.round_number,
        "title": item.title,
        "published_at": iso_utc(item.published_at),
        "is_current": False,
    } for item in archived_rounds]
    rounds.append({
        "round_number": poll.current_round,
        "title": poll.title,
        "published_at": iso_utc(poll.published_at),
        "is_current": True,
    })
    return rounds


def _validated_payload(payload, publishing):
    if not isinstance(payload, dict):
        raise ValueError("Poll data must be an object.")
    title = payload.get("title")
    description = payload.get("description", "")
    options = payload.get("options")
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 200:
        raise ValueError("Poll title is required and must be 200 characters or fewer.")
    if not isinstance(description, str) or len(description) > 20000:
        raise ValueError("Description must be 20,000 characters or fewer.")
    if not isinstance(options, list) or len(options) < 2:
        raise ValueError("A poll must have at least two options.")
    cleaned_options = []
    seen_option_ids = set()
    for option in options:
        if isinstance(option, str):
            option_id, label = None, option
        elif isinstance(option, dict):
            option_id, label = option.get("id"), option.get("label")
        else:
            raise ValueError("Each poll option must have a label.")
        if not isinstance(label, str) or not label.strip() or len(label.strip()) > 300:
            raise ValueError("Poll options must have a label of 300 characters or fewer.")
        if option_id is not None:
            if isinstance(option_id, bool) or not isinstance(option_id, int) or option_id <= 0 or option_id in seen_option_ids:
                raise ValueError("Poll option identifiers must be valid and unique.")
            seen_option_ids.add(option_id)
        if label.strip().casefold() in {item["label"].casefold() for item in cleaned_options}:
            raise ValueError("Poll options must be unique.")
        cleaned_options.append({"id": option_id, "label": label.strip()})

    no_expiry = payload.get("no_expiry", False)
    if not isinstance(no_expiry, bool):
        raise ValueError("No Expiry Date must be true or false.")
    start_at = parse_poll_datetime(payload.get("start_at"), "Start date and time") if payload.get("start_at") else None
    end_at = None if no_expiry else (
        parse_poll_datetime(payload.get("end_at"), "End date and time") if payload.get("end_at") else None
    )
    if publishing and start_at is None:
        raise ValueError("A start date and time are required before publishing.")
    if not no_expiry and end_at is None:
        raise ValueError("An end date and time are required unless No Expiry Date is selected.")
    if start_at and end_at and end_at <= start_at:
        raise ValueError("End date and time must be after the start date and time.")
    return {
        "title": title.strip(),
        "description": description.strip(),
        "options": cleaned_options,
        "start_at": start_at,
        "end_at": end_at,
        "no_expiry": no_expiry,
    }


def _apply_options(poll, values):
    current_options = {option.id: option for option in poll.options}
    retained_ids = {option["id"] for option in values["options"] if option["id"] is not None}
    if not retained_ids.issubset(current_options):
        raise ValueError("One or more poll options do not belong to this poll.")
    for option_id, option in current_options.items():
        if option_id in retained_ids:
            continue
        if PollVote.query.filter_by(option_id=option_id).first():
            raise ValueError("An option with votes cannot be removed.")
        db.session.delete(option)
    for position, value in enumerate(values["options"]):
        if value["id"] is None:
            poll.options.append(PollOption(label=value["label"], position=position))
        else:
            option = current_options[value["id"]]
            option.label = value["label"]
            option.position = position


def _status_filter(query, status, current):
    if status == "draft":
        return query.filter(
            Poll.is_published.is_(False),
            Poll.scheduled_publish_at.is_(None),
        )
    if status == "scheduled":
        return query.filter(
            Poll.is_published.is_(False),
            Poll.scheduled_publish_at.is_not(None),
        )
    if status == "closed":
        return query.filter(db.or_(
            db.and_(
                Poll.is_published.is_(True),
                Poll.manually_closed.is_(True),
            ),
            db.and_(
                Poll.is_published.is_(True),
                Poll.end_at.is_not(None),
                Poll.end_at <= current,
            ),
        ))
    if status == "upcoming":
        return query.filter(
            Poll.is_published.is_(True),
            Poll.manually_closed.is_(False),
            Poll.start_at.is_not(None),
            Poll.start_at > current,
            db.or_(Poll.end_at.is_(None), Poll.end_at > current),
        )
    if status == "active":
        return query.filter(
            Poll.is_published.is_(True),
            Poll.manually_closed.is_(False),
            db.or_(Poll.start_at.is_(None), Poll.start_at <= current),
            db.or_(Poll.end_at.is_(None), Poll.end_at > current),
        )
    return query


def _management_page(query, current):
    search = request.args.get("search", "").strip()
    status = request.args.get("status", "all").strip().lower() or "all"
    if status not in {"all", "draft", "scheduled", "upcoming", "active", "closed"}:
        return None, (jsonify({"message": "Select a valid poll status filter."}), 400)
    if search:
        query = query.filter(Poll.title.ilike(f"%{search}%"))
    page_raw = request.args.get("page", "1")
    page_size_raw = request.args.get("page_size", "10")
    try:
        page = int(page_raw)
        page_size = int(page_size_raw)
    except (TypeError, ValueError):
        return None, (jsonify({"message": "Page and page size must be valid integers."}), 400)
    if page < 1 or page_size not in {10, 20, 50}:
        return None, (jsonify({"message": "Page must be positive and page size must be 10, 20, or 50."}), 400)

    status_totals = {
        key: _status_filter(query, key, current).count()
        for key in ("draft", "scheduled", "upcoming", "active", "closed")
    }
    filtered = _status_filter(query, status, current)
    total = filtered.count()
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, total_pages)
    polls = filtered.order_by(Poll.created_at.desc(), Poll.id.desc()).offset(
        (page - 1) * page_size
    ).limit(page_size).all()
    return {
        "items": [serialize_poll(poll, include_private=True) for poll in polls],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "status_totals": status_totals,
    }, None


@bp.get("")
@jwt_required()
def list_polls():
    user = _current_user()
    if user is None:
        return jsonify({"message": "User not found."}), 404
    scope = request.args.get("scope", "visible")
    query = Poll.query
    if scope == "manage":
        denied = _management_denied(user)
        if denied:
            return denied
        publish_scheduled_polls()
        page, error = _management_page(query, poll_now_utc())
        if error:
            return error
        return jsonify(page)
    elif scope == "visible":
        publish_scheduled_polls()
        query = query.filter(Poll.is_published.is_(True))
    else:
        return jsonify({"message": "Select a valid poll scope."}), 400
    polls = query.order_by(Poll.created_at.desc(), Poll.id.desc()).all()
    return jsonify([serialize_poll(poll, user, include_private=scope == "manage") for poll in polls])


@bp.post("/internal/publish-scheduled")
def publish_due_polls():
    secret = request.headers.get("X-Internal-Secret")
    if not secret or secret != current_app.config.get("INTERNAL_TASK_SECRET"):
        return jsonify({"message": "Not authorized."}), 403
    return jsonify({"published": publish_scheduled_polls()})


@bp.post("")
@jwt_required()
def create_poll():
    user = _current_user()
    denied = _management_denied(user)
    if denied:
        return denied
    payload = request.get_json(silent=True)
    publish = isinstance(payload, dict) and payload.get("publish") is True
    if publish and isinstance(payload, dict) and payload.get("scheduled_publish_at"):
        return jsonify({"message": "Choose either Publish Now or Schedule for Later."}), 400
    scheduled_at = None
    if isinstance(payload, dict) and payload.get("scheduled_publish_at"):
        try:
            scheduled_at = parse_poll_datetime(payload["scheduled_publish_at"], "Schedule date and time")
            if scheduled_at <= poll_now_utc():
                raise ValueError("Schedule date and time must be in the future.")
        except ValueError as error:
            return jsonify({"message": str(error)}), 400
    try:
        values = _validated_payload(payload, publish or scheduled_at is not None)
    except ValueError as error:
        return jsonify({"message": str(error)}), 400
    current = poll_now_utc()
    poll = Poll(
        title=values["title"],
        description=values["description"],
        start_at=values["start_at"],
        end_at=values["end_at"],
        scheduled_publish_at=scheduled_at,
        is_published=publish,
        published_at=current if publish else None,
        created_by=user.id,
    )
    db.session.add(poll)
    for position, option in enumerate(values["options"]):
        poll.options.append(PollOption(label=option["label"], position=position))
    db.session.commit()
    return jsonify(serialize_poll(poll, user, include_private=True)), 201


@bp.get("/<int:poll_id>")
@jwt_required()
def get_poll(poll_id):
    user = _current_user()
    if user is None:
        return jsonify({"message": "User not found."}), 404
    poll = _poll_or_404(poll_id)
    if poll is None:
        return jsonify({"message": "Poll not found."}), 404
    if not poll.is_published:
        denied = _management_denied(user)
        if denied:
            return denied
    return jsonify(serialize_poll(poll, user, include_private=user.role in POLL_MANAGERS))


@bp.put("/<int:poll_id>")
@jwt_required()
def update_poll(poll_id):
    user = _current_user()
    denied = _management_denied(user)
    if denied:
        return denied
    poll = _poll_or_404(poll_id)
    if poll is None:
        return jsonify({"message": "Poll not found."}), 404
    payload = request.get_json(silent=True)
    publish = isinstance(payload, dict) and payload.get("publish") is True
    was_closed = poll.is_published and poll_status(poll) == "closed"
    if publish and isinstance(payload, dict) and payload.get("scheduled_publish_at"):
        return jsonify({"message": "Choose either Publish Now or Schedule for Later."}), 400
    scheduled_at = None
    if isinstance(payload, dict) and payload.get("scheduled_publish_at"):
        try:
            scheduled_at = parse_poll_datetime(payload["scheduled_publish_at"], "Schedule date and time")
            if scheduled_at <= poll_now_utc():
                raise ValueError("Schedule date and time must be in the future.")
        except ValueError as error:
            return jsonify({"message": str(error)}), 400
    if poll.is_published and scheduled_at is not None and not was_closed:
        return jsonify({"message": "Only a closed poll can be scheduled for a new round."}), 409
    if was_closed and not publish and scheduled_at is None:
        return jsonify({"message": "Choose Publish Now or Schedule for Later to edit a closed poll."}), 400
    current = poll_now_utc()
    closed_round = _round_snapshot(poll, current) if was_closed else None
    try:
        values = _validated_payload(
            payload,
            publish or scheduled_at is not None or poll.is_published,
        )
        if was_closed:
            if publish and values["start_at"] > current:
                raise ValueError("Start date and time must be now or earlier to publish immediately.")
            round_opens_at = max(
                scheduled_at or current,
                values["start_at"],
            )
            if values["end_at"] and values["end_at"] <= round_opens_at:
                raise ValueError("End date and time must be after the new round opens.")
        _apply_options(poll, values)
    except ValueError as error:
        db.session.rollback()
        return jsonify({"message": str(error)}), 400
    if closed_round is not None:
        db.session.add(closed_round)
        poll.current_round += 1
    poll.title = values["title"]
    poll.description = values["description"]
    poll.start_at = values["start_at"]
    poll.end_at = values["end_at"]
    if was_closed:
        poll.manually_closed = False
        poll.scheduled_publish_at = scheduled_at
        poll.is_published = publish
        poll.published_at = current if publish else None
    elif publish and not poll.is_published:
        poll.published_at = current
        poll.scheduled_publish_at = None
        poll.manually_closed = False
        poll.is_published = True
    elif not poll.is_published:
        poll.scheduled_publish_at = scheduled_at
        if scheduled_at is None:
            poll.published_at = None
        poll.manually_closed = False
    poll.updated_at = datetime.utcnow()
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"message": "This poll changed while you were editing it. Reload and try again."}), 409
    return jsonify(serialize_poll(poll, user, include_private=True))


@bp.post("/<int:poll_id>/cancel-schedule")
@jwt_required()
def cancel_scheduled_poll(poll_id):
    user = _current_user()
    denied = _management_denied(user)
    if denied:
        return denied
    poll = _poll_or_404(poll_id)
    if poll is None:
        return jsonify({"message": "Poll not found."}), 404
    if poll.is_published or poll.scheduled_publish_at is None:
        return jsonify({"message": "This poll is not scheduled."}), 409
    poll.scheduled_publish_at = None
    poll.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify(serialize_poll(poll, user, include_private=True))


@bp.post("/<int:poll_id>/close")
@jwt_required()
def close_poll(poll_id):
    user = _current_user()
    denied = _management_denied(user)
    if denied:
        return denied
    poll = _poll_or_404(poll_id)
    if poll is None:
        return jsonify({"message": "Poll not found."}), 404
    poll.manually_closed = True
    poll.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify(serialize_poll(poll, user, include_private=True))


@bp.post("/<int:poll_id>/votes")
@jwt_required()
def cast_vote(poll_id):
    user = _current_user()
    if user is None:
        return jsonify({"message": "User not found."}), 404
    if not user.is_active or user.employment_status == "left":
        return jsonify({"message": "Only active employees may vote."}), 403
    poll = _poll_or_404(poll_id)
    if poll is None or not poll.is_published:
        return jsonify({"message": "Poll not found."}), 404
    if not _poll_accepts_votes(poll):
        return jsonify({"message": "This poll is not open for voting."}), 409
    payload = request.get_json(silent=True)
    option_id = payload.get("option_id") if isinstance(payload, dict) else None
    comment = payload.get("comment", "") if isinstance(payload, dict) else ""
    if isinstance(option_id, bool) or not isinstance(option_id, int):
        return jsonify({"message": "Select a valid poll option."}), 400
    if not isinstance(comment, str) or len(comment) > 1000:
        return jsonify({"message": "Comment must be 1,000 characters or fewer."}), 400
    option = PollOption.query.filter_by(id=option_id, poll_id=poll.id).first()
    if option is None:
        return jsonify({"message": "Select an option belonging to this poll."}), 400
    if PollVote.query.filter_by(
        poll_id=poll.id,
        round_number=poll.current_round,
        user_id=user.id,
    ).first():
        return jsonify({"message": "You have already voted in this poll."}), 409
    vote = PollVote(
        poll_id=poll.id,
        round_number=poll.current_round,
        option_id=option.id,
        user_id=user.id,
        comment=comment.strip() or None,
    )
    db.session.add(vote)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"message": "You have already voted in this poll."}), 409
    return jsonify(serialize_poll(poll, user))


@bp.put("/<int:poll_id>/votes")
@jwt_required()
def update_vote(poll_id):
    user = _current_user()
    if user is None:
        return jsonify({"message": "User not found."}), 404
    if not user.is_active or user.employment_status == "left":
        return jsonify({"message": "Only active employees may update a response."}), 403
    poll = _poll_or_404(poll_id)
    if poll is None or not poll.is_published:
        return jsonify({"message": "Poll not found."}), 404
    if not _poll_accepts_votes(poll):
        return jsonify({"message": "This poll is not open for response changes."}), 409

    payload = request.get_json(silent=True)
    option_id = payload.get("option_id") if isinstance(payload, dict) else None
    comment = payload.get("comment", "") if isinstance(payload, dict) else ""
    if isinstance(option_id, bool) or not isinstance(option_id, int):
        return jsonify({"message": "Select a valid poll option."}), 400
    if not isinstance(comment, str) or len(comment) > 1000:
        return jsonify({"message": "Comment must be 1,000 characters or fewer."}), 400
    option = PollOption.query.filter_by(id=option_id, poll_id=poll.id).first()
    if option is None:
        return jsonify({"message": "Select an option belonging to this poll."}), 400
    vote = PollVote.query.filter_by(
        poll_id=poll.id,
        round_number=poll.current_round,
        user_id=user.id,
    ).first()
    if vote is None:
        return jsonify({"message": "You have not submitted a response to this poll."}), 404
    vote.option_id = option.id
    vote.comment = comment.strip() or None
    vote.created_at = datetime.utcnow()
    db.session.commit()
    return jsonify(serialize_poll(poll, user))


@bp.delete("/<int:poll_id>/votes")
@jwt_required()
def delete_vote(poll_id):
    user = _current_user()
    if user is None:
        return jsonify({"message": "User not found."}), 404
    if not user.is_active or user.employment_status == "left":
        return jsonify({"message": "Only active employees may delete a response."}), 403
    poll = _poll_or_404(poll_id)
    if poll is None or not poll.is_published:
        return jsonify({"message": "Poll not found."}), 404
    if not _poll_accepts_votes(poll):
        return jsonify({"message": "This poll is not open for response changes."}), 409
    vote = PollVote.query.filter_by(
        poll_id=poll.id,
        round_number=poll.current_round,
        user_id=user.id,
    ).first()
    if vote is None:
        return jsonify({"message": "You have not submitted a response to this poll."}), 404
    db.session.delete(vote)
    db.session.commit()
    return jsonify({"message": "Your poll response was deleted."})


@bp.get("/<int:poll_id>/results")
@jwt_required()
def poll_results(poll_id):
    user = _current_user()
    denied = _management_denied(user)
    if denied:
        return denied
    poll = _poll_or_404(poll_id)
    if poll is None:
        return jsonify({"message": "Poll not found."}), 404
    round_number, archived, error = _selected_round(poll)
    if error:
        return error
    eligible = archived.eligible_employees if archived else _eligible_employee_count()
    total_votes = PollVote.query.filter_by(
        poll_id=poll.id,
        round_number=round_number,
    ).count()
    option_results = []
    for option in _round_options(poll, archived):
        count = PollVote.query.filter_by(
            poll_id=poll.id,
            round_number=round_number,
            option_id=option["id"],
        ).count()
        option_results.append({
            "option_id": option["id"],
            "label": option["label"],
            "votes": count,
            "percentage": round((count / total_votes) * 100, 1) if total_votes else 0,
        })
    return jsonify({
        "poll": _round_poll_data(poll, user, round_number, archived),
        "round_number": round_number,
        "current_round": poll.current_round,
        "rounds": _available_rounds(poll),
        "eligible_employees": eligible,
        "total_votes": total_votes,
        "not_voted": max(eligible - total_votes, 0),
        "participation_percentage": round((total_votes / eligible) * 100, 1) if eligible else 0,
        "options": option_results,
    })


@bp.get("/<int:poll_id>/export.pdf")
@jwt_required()
def export_poll_results_pdf(poll_id):
    user = _current_user()
    denied = _management_denied(user)
    if denied:
        return denied
    poll = _poll_or_404(poll_id)
    if poll is None:
        return jsonify({"message": "Poll not found."}), 404
    round_number, archived, error = _selected_round(poll)
    if error:
        return error
    eligible = archived.eligible_employees if archived else _eligible_employee_count()
    votes = PollVote.query.join(User).filter(
        PollVote.poll_id == poll.id,
        PollVote.round_number == round_number,
    ).order_by(User.full_name.asc(), PollVote.created_at.asc()).all()
    total_votes = len(votes)
    statistics = {
        "eligible_employees": eligible,
        "total_votes": total_votes,
        "not_voted": max(eligible - total_votes, 0),
        "participation_percentage": round((total_votes / eligible) * 100, 1) if eligible else 0,
    }
    option_results = []
    options = _round_options(poll, archived)
    option_labels = {option["id"]: option["label"] for option in options}
    for option in options:
        count = sum(1 for vote in votes if vote.option_id == option["id"])
        option_results.append({
            "label": option["label"],
            "votes": count,
            "percentage": round((count / total_votes) * 100, 1) if total_votes else 0,
        })
    response_rows = [{
        "employee_id": vote.user.employee_code,
        "employee_name": vote.user.full_name,
        "department": vote.user.department.name if vote.user.department else None,
        "selected_option": option_labels[vote.option_id],
        "comment": vote.comment,
        "voted_at": vote.created_at,
    } for vote in votes]
    pdf_poll = poll
    if archived:
        pdf_poll = SimpleNamespace(
            id=poll.id,
            title=archived.title,
            description=archived.description,
            created_at=poll.created_at,
            published_at=archived.published_at,
            end_at=archived.end_at,
            is_published=True,
            manually_closed=True,
            scheduled_publish_at=None,
            start_at=archived.start_at,
        )
    pdf = generate_poll_results_pdf(
        pdf_poll,
        statistics,
        option_results,
        response_rows,
        datetime.utcnow(),
    )
    filename = secure_filename(poll.title) or f"poll-{poll.id}"
    return send_file(
        pdf,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{filename}-results.pdf",
    )


@bp.get("/<int:poll_id>/responses")
@jwt_required()
def poll_responses(poll_id):
    user = _current_user()
    denied = _management_denied(user)
    if denied:
        return denied
    poll = _poll_or_404(poll_id)
    if poll is None:
        return jsonify({"message": "Poll not found."}), 404
    round_number, archived, error = _selected_round(poll)
    if error:
        return error
    options = _round_options(poll, archived)
    option_labels = {option["id"]: option["label"] for option in options}
    query = PollVote.query.join(User).filter(
        PollVote.poll_id == poll.id,
        PollVote.round_number == round_number,
    )
    search = request.args.get("search", "").strip()
    if search:
        query = query.filter(User.full_name.ilike(f"%{search}%"))
    option_id = request.args.get("option_id", "").strip()
    if option_id:
        try:
            selected_option_id = int(option_id)
        except ValueError:
            return jsonify({"message": "Select a valid poll option filter."}), 400
        if selected_option_id not in option_labels:
            return jsonify({"message": "Select an option belonging to this poll."}), 400
        query = query.filter(PollVote.option_id == selected_option_id)
    votes = query.order_by(User.full_name.asc(), PollVote.created_at.asc()).all()
    return jsonify([{
        "employee_id": vote.user.employee_code,
        "employee_name": vote.user.full_name,
        "department": vote.user.department.name if vote.user.department else None,
        "option_id": vote.option_id,
        "selected_option": option_labels[vote.option_id],
        "comment": vote.comment,
        "voted_at": vote.created_at.isoformat() + "Z",
        "round_number": round_number,
    } for vote in votes])
