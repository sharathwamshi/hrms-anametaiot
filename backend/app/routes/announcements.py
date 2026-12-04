import io
import json
import os
import uuid
import warnings

from flask import Blueprint, current_app, jsonify, request, send_from_directory
from flask_jwt_extended import get_jwt_identity, jwt_required
from PIL import Image, UnidentifiedImageError
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import Announcement, Department, User
from app.roles import ALL_ROLES, EMPLOYEE, ROLE_LABELS
from app.utils.official_announcements import (
    announcement_status,
    audience_applies,
    announcement_audiences as get_announcement_audiences,
    birthday_announcements,
    displaced_no_expiry_announcement_ids,
    now_ist,
    announcement_image_records,
    serialize_announcement,
    sort_announcements_by_publication,
    utc_naive,
    validate_payload,
)


bp = Blueprint("official_announcements", __name__, url_prefix="/api/announcements")
IMAGE_EXTENSIONS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}
IMAGE_MIME_TYPES = {"image/png", "image/jpeg", "image/jpg"}


def _current_user():
    return db.session.get(User, int(get_jwt_identity()))


def _management_denied(user):
    if user is None:
        return jsonify({"message": "User not found."}), 404
    if user.role == EMPLOYEE:
        return jsonify({"message": "Employees can view announcements but cannot manage them."}), 403
    return None


def _read_announcement_request():
    if request.mimetype != "multipart/form-data":
        return request.get_json(silent=True), [], [], False

    raw_payload = request.form.get("payload")
    try:
        payload = json.loads(raw_payload) if raw_payload else None
    except (TypeError, ValueError) as error:
        raise ValueError("Announcement data must be valid JSON.") from error
    image_uploads = request.files.getlist("images")
    if not any(upload.filename for upload in image_uploads):
        image_uploads = request.files.getlist("image")
    return (
        payload,
        [upload for upload in image_uploads if upload.filename],
        request.form.getlist("remove_image_ids"),
        request.form.get("remove_image") == "true",
    )


def _store_announcement_image(upload):
    display_filename = secure_filename(upload.filename)
    if not display_filename:
        raise ValueError("A valid image filename is required.")
    extension = os.path.splitext(display_filename)[1].lower()
    expected_format = IMAGE_EXTENSIONS.get(extension)
    if not expected_format:
        raise ValueError("Images must be PNG, JPG, or JPEG files.")

    mime_type = (upload.mimetype or "").lower()
    expected_mime_types = {"image/png"} if expected_format == "PNG" else {"image/jpeg", "image/jpg"}
    if mime_type and (mime_type not in IMAGE_MIME_TYPES or mime_type not in expected_mime_types):
        raise ValueError("Images must be PNG, JPG, or JPEG files.")

    limit = current_app.config["MAX_ANNOUNCEMENT_IMAGE_BYTES"]
    content = upload.stream.read(limit + 1)
    upload.stream.seek(0)
    if not content:
        raise ValueError("The selected image is empty.")
    if len(content) > limit:
        raise ValueError(f"Images must be {limit // (1024 * 1024)} MB or smaller.")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content)) as image:
                if image.format != expected_format:
                    raise ValueError("The image content does not match its file type.")
                if image.width * image.height > 50_000_000:
                    raise ValueError("Images must contain no more than 50 megapixels.")
                image.verify()
    except ValueError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise ValueError("Upload a valid PNG, JPG, or JPEG image.") from error

    image_id = uuid.uuid4().hex
    storage_key = f"{image_id}{extension}"
    folder = current_app.config["ANNOUNCEMENT_IMAGE_FOLDER"]
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, storage_key)
    try:
        with open(path, "xb") as stored:
            stored.write(content)
    except OSError:
        _remove_announcement_image(storage_key)
        raise
    return {
        "id": image_id,
        "filename": display_filename[:255] or f"image{extension}",
        "storage_key": storage_key,
        "size": len(content),
    }


def _store_announcement_images(uploads):
    records, total_bytes = [], 0
    try:
        for upload in uploads:
            record = _store_announcement_image(upload)
            total_bytes += record["size"]
            if total_bytes > current_app.config["MAX_ANNOUNCEMENT_UPLOAD_BYTES"]:
                _remove_announcement_image(record["storage_key"])
                raise ValueError("Selected images must total 8 MB or less per save.")
            records.append(record)
    except (OSError, ValueError):
        for record in records:
            _remove_announcement_image(record["storage_key"])
        raise
    return records


def _remove_announcement_image(filename):
    if not filename or os.path.basename(filename) != filename or "\\" in filename:
        return
    path = os.path.join(current_app.config["ANNOUNCEMENT_IMAGE_FOLDER"], filename)
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except OSError:
        current_app.logger.exception("Could not remove an obsolete announcement image.")


def _commit_announcement(new_records=None, old_records=None):
    new_records = new_records or []
    old_records = old_records or []
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        for record in new_records:
            _remove_announcement_image(record["storage_key"])
        current_app.logger.exception("Could not save announcement data.")
        return jsonify({"message": "Could not save this announcement."}), 500
    for record in old_records:
        _remove_announcement_image(record["storage_key"])
    return None


def _announcement_image_size(record):
    size = record.get("size")
    if isinstance(size, int) and size >= 0:
        return size
    path = os.path.join(current_app.config["ANNOUNCEMENT_IMAGE_FOLDER"], record["storage_key"])
    try:
        return os.path.getsize(path)
    except FileNotFoundError:
        current_app.logger.warning("An announcement image reference points to a missing file.")
        return 0


@bp.get("")
@jwt_required()
def list_announcements():
    user = _current_user()
    if user is None:
        return jsonify({"message": "User not found."}), 404
    scope = request.args.get("scope", "visible")
    status_filter = request.args.get("status", "all" if scope == "manage" else "active")
    if status_filter not in {"all", "active", "scheduled", "expired", "history"}:
        return jsonify({"message": "Select a valid announcement status."}), 400

    current = utc_naive(now_ist())
    query = Announcement.query.filter(Announcement.deleted_at.is_(None))
    if scope == "manage":
        denied = _management_denied(user)
        if denied:
            return denied
    elif scope == "visible":
        query = query.filter(
            db.or_(Announcement.publish_at <= current, Announcement.publish_at.is_(None))
        )
        if status_filter == "active":
            query = query.filter(
                db.or_(Announcement.expires_at > current, Announcement.expires_at.is_(None))
            )
        elif status_filter == "expired":
            query = query.filter(Announcement.expires_at <= current)
        elif status_filter == "scheduled":
            query = query.filter(db.false())
    else:
        return jsonify({"message": "Select a valid announcement scope."}), 400

    rows = query.order_by(Announcement.publish_at.desc(), Announcement.id.desc()).all()
    displaced_ids = displaced_no_expiry_announcement_ids(
        user if scope == "visible" else None,
        current,
    )
    announcements = []
    for row in rows:
        status = announcement_status(row, current)
        if status == "active" and row.id in displaced_ids:
            status = "history"
        if scope == "visible":
            if not audience_applies(get_announcement_audiences(row), user):
                continue
            if status_filter == "history":
                if status not in {"expired", "history"}:
                    continue
            elif status_filter != "all" and status != status_filter:
                continue
        if scope == "manage" and status_filter != "all":
            if status_filter == "history":
                if status not in {"expired", "history"}:
                    continue
            elif status != status_filter:
                continue
        announcements.append(serialize_announcement(row, status))
    if status_filter in {"all", "active"}:
        announcements.extend(birthday_announcements())
    return jsonify(sort_announcements_by_publication(announcements))


@bp.get("/audiences")
@jwt_required()
def announcement_audiences():
    user = _current_user()
    denied = _management_denied(user)
    if denied:
        return denied
    active_users = User.query.filter(
        User.is_active.is_(True),
        User.employment_status != "left",
    ).order_by(User.full_name.asc(), User.id.asc()).all()
    departments = Department.query.order_by(Department.name.asc(), Department.id.asc()).all()
    return jsonify({
        "roles": [{"value": role, "label": ROLE_LABELS.get(role, role)} for role in ALL_ROLES],
        "departments": [{"id": department.id, "name": department.name} for department in departments],
        "users": [{
            "id": person.id,
            "full_name": person.full_name,
            "role": person.role,
            "role_label": ROLE_LABELS.get(person.role, person.role),
            "designation": person.designation,
            "department": person.department.name if person.department else None,
            "department_id": person.department_id,
            "avatar_url": person.avatar_url,
        } for person in active_users],
    })


@bp.post("")
@jwt_required()
def create_announcement():
    user = _current_user()
    denied = _management_denied(user)
    if denied:
        return denied
    try:
        payload, image_uploads, _remove_image_ids, _remove_all_images = _read_announcement_request()
        values = validate_payload(payload)
    except ValueError as error:
        return jsonify({"message": str(error)}), 400
    try:
        image_records = _store_announcement_images(image_uploads)
    except ValueError as error:
        return jsonify({"message": str(error)}), 400
    except OSError:
        current_app.logger.exception("Could not store announcement image.")
        return jsonify({"message": "Could not store the announcement image."}), 500
    announcement = Announcement(
        title=values["title"],
        body=values["message"],
        links=values["links"],
        image_files=image_records or None,
        category=values["category"],
        priority=values["priority"],
        audiences=values["audiences"],
        publish_at=values["publish_at"],
        expires_at=values["expires_at"],
        posted_by=user.id,
    )
    db.session.add(announcement)
    commit_error = _commit_announcement(image_records)
    if commit_error:
        return commit_error
    return jsonify(serialize_announcement(announcement)), 201


@bp.put("/<int:announcement_id>")
@jwt_required()
def update_announcement(announcement_id):
    user = _current_user()
    denied = _management_denied(user)
    if denied:
        return denied
    announcement = Announcement.query.filter_by(
        id=announcement_id,
        deleted_at=None,
    ).first()
    if announcement is None:
        return jsonify({"message": "Announcement not found."}), 404
    try:
        payload, image_uploads, remove_image_ids, remove_all_images = _read_announcement_request()
        values = validate_payload(payload)
    except ValueError as error:
        return jsonify({"message": str(error)}), 400
    old_image_records = announcement_image_records(announcement)
    old_image_ids = {image["id"] for image in old_image_records}
    removed_ids = set(remove_image_ids)
    if remove_all_images:
        removed_ids.update(old_image_ids)
    if not removed_ids.issubset(old_image_ids):
        return jsonify({"message": "One or more selected images are unavailable."}), 400
    removed_records = [image for image in old_image_records if image["id"] in removed_ids]
    preserved_records = [image for image in old_image_records if image["id"] not in removed_ids]
    new_image_records = []
    try:
        if image_uploads:
            new_image_records = _store_announcement_images(image_uploads)
        total_size = (
            sum(_announcement_image_size(image) for image in preserved_records)
            if removed_ids or new_image_records
            else 0
        )
    except ValueError as error:
        return jsonify({"message": str(error)}), 400
    except OSError:
        for image in new_image_records:
            _remove_announcement_image(image["storage_key"])
        current_app.logger.exception("Could not read existing announcement images.")
        return jsonify({"message": "Could not update this announcement's images."}), 500

    if total_size + sum(image["size"] for image in new_image_records) > current_app.config["MAX_ANNOUNCEMENT_TOTAL_IMAGE_BYTES"]:
        for image in new_image_records:
            _remove_announcement_image(image["storage_key"])
        return jsonify({"message": "An announcement can contain up to 50 MB of images."}), 400

    announcement.title = values["title"]
    announcement.body = values["message"]
    if removed_ids or new_image_records:
        announcement.image_files = preserved_records + new_image_records or None
        announcement.image_filename = None
    if "links" in payload:
        announcement.links = values["links"]
    announcement.category = values["category"]
    announcement.priority = values["priority"]
    announcement.audiences = values["audiences"]
    announcement.audience_role = None
    announcement.publish_at = values["publish_at"]
    announcement.expires_at = values["expires_at"]
    announcement.updated_by = user.id
    announcement.updated_at = utc_naive(now_ist())
    commit_error = _commit_announcement(new_image_records, removed_records)
    if commit_error:
        return commit_error
    return jsonify(serialize_announcement(announcement))


def _serve_announcement_image(announcement_id, image_id=None):
    user = _current_user()
    if user is None:
        return jsonify({"message": "User not found."}), 404
    announcement = Announcement.query.filter_by(
        id=announcement_id,
        deleted_at=None,
    ).first()
    if announcement is None:
        return jsonify({"message": "Announcement image not found."}), 404

    current = utc_naive(now_ist())
    publish_at = announcement.publish_at or announcement.created_at or current
    if user.role == EMPLOYEE and (
        publish_at > current
        or not audience_applies(get_announcement_audiences(announcement), user)
    ):
        return jsonify({"message": "Announcement image not found."}), 404

    records = announcement_image_records(announcement)
    record = next(
        (image for image in records if image_id is None or image["id"] == image_id),
        None,
    )
    if record is None:
        return jsonify({"message": "Announcement image not found."}), 404
    filename = record["storage_key"]
    extension = os.path.splitext(filename)[1].lower()

    response = send_from_directory(
        current_app.config["ANNOUNCEMENT_IMAGE_FOLDER"],
        filename,
        mimetype="image/png" if extension == ".png" else "image/jpeg",
        as_attachment=False,
    )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@bp.get("/<int:announcement_id>/image")
@jwt_required()
def get_announcement_image(announcement_id):
    return _serve_announcement_image(announcement_id)


@bp.get("/<int:announcement_id>/images/<image_id>")
@jwt_required()
def get_announcement_image_by_id(announcement_id, image_id):
    return _serve_announcement_image(announcement_id, image_id)


@bp.delete("/<int:announcement_id>")
@jwt_required()
def delete_announcement(announcement_id):
    user = _current_user()
    denied = _management_denied(user)
    if denied:
        return denied
    announcement = Announcement.query.filter_by(
        id=announcement_id,
        deleted_at=None,
    ).first()
    if announcement is None:
        return jsonify({"message": "Announcement not found."}), 404
    announcement.deleted_at = utc_naive(now_ist())
    announcement.updated_by = user.id
    db.session.commit()
    return jsonify({"message": "Announcement archived."})
