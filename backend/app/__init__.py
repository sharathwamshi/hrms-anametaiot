
from flask import Flask, jsonify
import os

from config import Config
from app.extensions import db, jwt, cors, bcrypt


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    with app.app_context():
        from sqlalchemy import inspect, text

        inspector = inspect(db.engine)
        if "users" in inspector.get_table_names():
            user_columns = {column["name"] for column in inspector.get_columns("users")}
            if "blood_group" not in user_columns:
                db.session.execute(text(
                    "ALTER TABLE users ADD COLUMN blood_group VARCHAR(10) NULL"
                ))
                db.session.commit()
            if "marital_status" not in user_columns:
                db.session.execute(text(
                    "ALTER TABLE users ADD COLUMN marital_status VARCHAR(30) NULL"
                ))
                db.session.commit()
            if "ifsc_code" not in user_columns:
                db.session.execute(text(
                    "ALTER TABLE users ADD COLUMN ifsc_code VARCHAR(11) NULL"
                ))
                db.session.commit()
    jwt.init_app(app)
    bcrypt.init_app(app)
    cors.init_app(
        app,
        resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}},
        supports_credentials=True,
    )

    from app.models import User

    # Immediately revoke access for removed or deactivated users.
    @jwt.token_in_blocklist_loader
    def _account_no_longer_active(_jwt_header, jwt_payload):
        if jwt_payload.get("type") != "access":
            return False

        user = db.session.get(User, int(jwt_payload["sub"]))
        if user is None or not user.is_active:
            return True
        # Role change, password reset or "sign out everywhere" bumps token_version.
        if int(jwt_payload.get("tv", 0) or 0) != int(getattr(user, "token_version", 0) or 0):
            return True
        # A read-only "view as" token dies as soon as its session is ended.
        if jwt_payload.get("isid"):
            from app.models.admin import ImpersonationSession
            session = db.session.get(ImpersonationSession, int(jwt_payload["isid"]))
            if session is None or session.ended_at is not None:
                return True
        return False

    @jwt.revoked_token_loader
    def _revoked_response(_jwt_header, jwt_payload):
        user = db.session.get(User, int(jwt_payload["sub"]))
        if user is None:
            return jsonify({"message": "The employee record for this account could not be found."}), 401
        if not user.is_active:
            return jsonify({"message": "This account is no longer active."}), 401
        return jsonify({"message": "Your session has ended. Please sign in again.", "session_revoked": True}), 401

    _register_super_admin_hooks(app)

    from app.routes.auth import bp as auth_bp
    from app.routes.employees import bp as employees_bp
    from app.routes.attendance import bp as attendance_bp
    from app.routes.leave import bp as leave_bp
    from app.routes.payroll import bp as payroll_bp
    from app.routes.recruitment import bp as recruitment_bp
    from app.routes.screening import bp as screening_bp
    from app.routes.mocktest import bp as mocktest_bp
    from app.routes.offers import bp as offers_bp
    from app.routes.documents import bp as documents_bp
    from app.routes.employee_profile import bp as employee_profile_bp
    from app.routes.insurance import bp as insurance_bp
    from app.routes.vendors import bp as vendors_bp
    from app.routes.dashboard import bp as dashboard_bp
    from app.routes.announcements import bp as announcements_bp
    from app.routes.polls import bp as polls_bp
    from app.routes.misc import bp as misc_bp
    from app.routes.notifications import bp as notifications_bp
    from app.routes.exports import bp as exports_bp
    from app.routes.resignation import bp as resignation_bp
    from app.routes.admin import bp as admin_bp
    from app.routes.contract_payroll import bp as contract_payroll_bp
    from app.routes.contract_exit import bp as contract_exit_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(employees_bp)
    app.register_blueprint(attendance_bp)
    app.register_blueprint(leave_bp)
    app.register_blueprint(payroll_bp)
    app.register_blueprint(recruitment_bp)
    app.register_blueprint(screening_bp)
    app.register_blueprint(mocktest_bp)
    app.register_blueprint(offers_bp)
    app.register_blueprint(documents_bp)
    app.register_blueprint(employee_profile_bp)
    app.register_blueprint(insurance_bp)
    app.register_blueprint(vendors_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(announcements_bp)
    app.register_blueprint(polls_bp)
    app.register_blueprint(misc_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(exports_bp)
    app.register_blueprint(resignation_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(contract_payroll_bp)
    app.register_blueprint(contract_exit_bp)

    # Serve public uploaded files while blocking protected document paths.
    from flask import send_from_directory

    @app.get("/static/uploads/<path:filepath>")
    def uploaded_file(filepath):
        normalized_path = os.path.normpath(
            filepath.replace("/", os.sep).replace("\\", os.sep)
        )
        normalized_path = normalized_path.replace("\\", "/").casefold()
        path_parts = normalized_path.split("/")

        # Employee documents require authenticated access.
        if normalized_path.startswith("documents/"):
            return jsonify({
                "message": "Employee documents require authenticated access."
            }), 404

        # Vendor agreement PDFs must not be served through this public route.
        if "vendor_agreements" in path_parts:
            return jsonify({"message": "Resource not found."}), 404
        if "payslips" in path_parts:
            return jsonify({"message": "Payslips require authenticated access."}), 404

        return send_from_directory(app.config["UPLOAD_FOLDER"], filepath)

    @app.get("/api/health")
    def health():
        return jsonify(
            {
                "status": "ok",
                "service": app.config["COMPANY_NAME"],
                "powered_by": app.config["POWERED_BY"],
            }
        )

    @app.errorhandler(404)
    def not_found(_e):
        return jsonify({"message": "Resource not found."}), 404

    @app.errorhandler(500)
    def server_error(_e):
        return jsonify({
            "message": "Something went wrong on our end. Please try again."
        }), 500

    return app


# ---------------------------------------------------------------------------
# Super Admin console hooks: read-only "view as" guard + organisation audit log
# ---------------------------------------------------------------------------
_MUTATING = {"POST", "PUT", "PATCH", "DELETE"}
# High-volume or already-audited calls that would only add noise to the trail.
_AUDIT_SKIP_PREFIXES = (
    "/api/auth/login", "/api/auth/refresh", "/api/attendance/location-check",
    "/api/notifications/register-device", "/api/notifications/unregister-device",
    "/api/attendance/internal/", "/api/insurance/internal/", "/api/vendors/internal/",
    "/api/polls/internal/",
)
_DOWNLOAD_MARKERS = ("/export", "/download", "/pdf", "export.pdf", "/document", "/selfie/")


def _register_super_admin_hooks(app):
    from flask import request
    from flask_jwt_extended import get_jwt, verify_jwt_in_request

    @app.before_request
    def _block_writes_in_view_as():
        if request.method not in _MUTATING or not request.path.startswith("/api/"):
            return None
        if request.path.startswith("/api/admin/view-as/end"):
            return None
        try:
            verify_jwt_in_request(optional=True)
            claims = get_jwt() or {}
        except Exception:
            return None
        if claims.get("ro"):
            return jsonify({"message": "You are viewing as another person (read-only). Exit view-as to make changes."}), 403
        return None

    @app.after_request
    def _audit_request(response):
        try:
            path = request.path
            if not path.startswith("/api/") or request.method == "OPTIONS":
                return response
            is_write = request.method in _MUTATING
            is_download = request.method == "GET" and any(marker in path for marker in _DOWNLOAD_MARKERS)
            if not (is_write or is_download) or path.startswith(_AUDIT_SKIP_PREFIXES):
                return response
            from app.utils.audit import audit, scrub
            try:
                verify_jwt_in_request(optional=True)
                claims = get_jwt() or {}
            except Exception:
                claims = {}
            if not claims.get("sub"):
                return response
            detail = None
            if is_write:
                body = request.get_json(silent=True)
                if body is None and request.form:
                    body = {key: request.form.get(key) for key in list(request.form.keys())[:40]}
                if request.files:
                    body = dict(body or {}, _files=[f.filename for f in request.files.values()][:10])
                if path.startswith("/api/export/table") and isinstance(body, dict):
                    body = {"filename": body.get("filename"), "title": body.get("title"),
                            "rows": len(body.get("rows") or []), "columns": len(body.get("headers") or [])}
                    is_download = True
                detail = scrub(body) if body is not None else None
            elif request.args:
                detail = {"query": scrub(request.args.to_dict())}
            view_args = request.view_args or {}
            entity_id = next((v for v in view_args.values() if isinstance(v, int)), None)
            # Whatever the view did not commit would have been rolled back at teardown anyway;
            # roll it back now so only the audit row is written.
            db.session.rollback()
            audit(
                ("download" if is_download else request.method.lower()) + ":" + (request.endpoint or path),
                entity_type=(request.blueprint or None),
                entity_id=entity_id,
                detail=detail,
                status_code=response.status_code,
            )
            db.session.commit()
        except Exception:  # auditing must never break the response
            try:
                db.session.rollback()
            except Exception:
                pass
        return response
