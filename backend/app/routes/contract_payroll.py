"""Contract Payroll (/api/payroll/contract).

Contract users have no attendance, so their payslips can't come from the normal
attendance-based payroll run. Here Finance, Operations, Super Admin — and Managers
for the contract users assigned to them — enter each person's days for the month
(by hand or from an Excel import), generate draft payslips + PDFs from those days,
check them, and publish them manually. Nothing is generated or published automatically.

It reuses the existing payslip engine (salary structures, company PDF template,
draft → publish, revisions, payroll audit) from app.routes.payroll.
"""
import calendar
import io
from datetime import datetime

from flask import Blueprint, jsonify, request, current_app
from flask_jwt_extended import get_jwt, get_jwt_identity
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.extensions import db
from app.models import ContractPayrollDays, Payslip, SalaryStructure, User, VendorHire, Vendor
from app.roles import CONTRACT_EMPLOYEE, CONTRACT_PAYROLL_ROLES, MANAGER
from app.utils.security import roles_required
from app.routes import payroll as P

bp = Blueprint("contract_payroll", __name__, url_prefix="/api/payroll/contract")

PUBLISHED = P.PUBLISHED_STATUSES
MAX_ROWS = 500
TEMPLATE_HEADERS = ["Employee code", "Name", "Working days", "Days worked", "Paid days", "LOP days", "Note"]


# ---------------------------------------------------------------------------
# Scope and helpers
# ---------------------------------------------------------------------------

def _actor():
    return int(get_jwt_identity()), get_jwt().get("role")


def _scope_query():
    """Contract users this person may prepare payroll for."""
    actor_id, role = _actor()
    query = User.query.filter(User.role == CONTRACT_EMPLOYEE, User.is_active.is_(True))
    if role == MANAGER:
        query = query.filter(User.manager_id == actor_id)
    return query


def _in_scope(user):
    if user is None or user.role != CONTRACT_EMPLOYEE:
        return False
    actor_id, role = _actor()
    return role != MANAGER or user.manager_id == actor_id


def _period():
    source = request.get_json(silent=True) if request.method != "GET" else request.args
    source = source or {}
    if request.method != "GET" and not isinstance(source, dict):
        raise ValueError("Send the month and year.")
    return P._validate_period({"month": source.get("month"), "year": source.get("year")})


def _number(value, label, row_label=""):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise ValueError(f"{row_label}{label} must be a number.")
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError(f"{row_label}{label} must be a number.")
    if number < 0:
        raise ValueError(f"{row_label}{label} can't be negative.")
    if number > 31:
        raise ValueError(f"{row_label}{label} can't be more than 31.")
    if round(number * 2) != number * 2:
        raise ValueError(f"{row_label}{label} must be in whole or half days.")
    return number


def _clean_days(raw, month, year, row_label=""):
    """Validate one row of days. Paid days defaults to days worked;
    loss-of-pay defaults to working days − paid days."""
    days_in_month = calendar.monthrange(year, month)[1]
    working = _number(raw.get("working_days"), "Working days", row_label)
    worked = _number(raw.get("days_worked"), "Days worked", row_label)
    if working is None:
        raise ValueError(f"{row_label}Working days is required.")
    if worked is None:
        raise ValueError(f"{row_label}Days worked is required.")
    paid = _number(raw.get("paid_days"), "Paid days", row_label)
    if paid is None:
        paid = worked
    lop = _number(raw.get("lop_days"), "LOP days", row_label)
    if lop is None:
        lop = max(0.0, working - paid)
    if working > days_in_month:
        raise ValueError(f"{row_label}Working days can't be more than the {days_in_month} days in the month.")
    if worked > working:
        raise ValueError(f"{row_label}Days worked can't be more than working days.")
    if paid > days_in_month:
        raise ValueError(f"{row_label}Paid days can't be more than the {days_in_month} days in the month.")
    if lop > working:
        raise ValueError(f"{row_label}LOP days can't be more than working days.")
    note = (raw.get("note") or "")
    note = str(note).strip()[:255] or None
    return {"working_days": working, "days_worked": worked, "paid_days": paid, "lop_days": lop, "note": note}


def _vendor_names(user_ids):
    if not user_ids:
        return {}
    rows = (
        db.session.query(VendorHire.employee_id, Vendor.name)
        .join(Vendor, Vendor.id == VendorHire.vendor_id)
        .filter(VendorHire.employee_id.in_(user_ids))
        .order_by(VendorHire.id.desc())
        .all()
    )
    names = {}
    for employee_id, name in rows:
        names.setdefault(employee_id, name)
    return names


def _structure_problem(user):
    structure = SalaryStructure.query.filter_by(user_id=user.id).first()
    if not user.company_name or user.company_name not in P.COMPANIES:
        return "Assign a payroll company first."
    if not structure or (structure.is_ctc_only and not structure.salary_template):
        return "Assign a salary structure first."
    if structure.salary_template and not (structure.annual_ctc and float(structure.annual_ctc) > 0):
        return "Set a positive Annual CTC first."
    return None


def _attendance_from_days(days, month, year):
    """The attendance shape the payslip engine expects, built from entered days."""
    return {
        "days_in_month": calendar.monthrange(year, month)[1],
        "working_days": days.working_days,
        "present_days": days.days_worked,
        "leave_days": 0.0,
        "paid_days": days.paid_days,
        "lop_days": days.lop_days,
    }


def _row(user, month, year, days, payslip, vendor_name):
    return {
        "user_id": user.id,
        "employee_code": user.employee_code,
        "full_name": user.full_name,
        "email": user.email,
        "designation": user.designation,
        "company_name": user.company_name,
        "manager_id": user.manager_id,
        "manager_name": user.manager.full_name if user.manager else None,
        "vendor_name": vendor_name,
        "structure_problem": _structure_problem(user),
        "days": days.to_dict() if days else None,
        "payslip": {
            "id": payslip.id,
            "status": payslip.status,
            "net_pay": payslip.net_pay,
            "gross_earnings": payslip.gross_earnings,
            "earnings": payslip.earnings or [],
            "lop_days": payslip.lop_days,
            "has_pdf": bool(payslip.pdf_path),
            "generated_at": payslip.generated_at.isoformat() if payslip.generated_at else None,
            "published_at": payslip.published_at.isoformat() if payslip.published_at else None,
        } if payslip else None,
    }


# ---------------------------------------------------------------------------
# List
# ---------------------------------------------------------------------------

@bp.get("")
@roles_required(*CONTRACT_PAYROLL_ROLES)
def list_contract_payroll():
    try:
        month, year = _period()
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    query = _scope_query()
    company = request.args.get("company")
    if company:
        query = query.filter(User.company_name == company)
    users = query.order_by(User.full_name.asc()).all()
    ids = [u.id for u in users]
    days = {d.user_id: d for d in ContractPayrollDays.query.filter(
        ContractPayrollDays.user_id.in_(ids or [0]),
        ContractPayrollDays.month == month, ContractPayrollDays.year == year).all()}
    slips = {p.user_id: p for p in Payslip.query.filter(
        Payslip.user_id.in_(ids or [0]), Payslip.month == month, Payslip.year == year).all()}
    vendors = _vendor_names(ids)
    rows = [_row(u, month, year, days.get(u.id), slips.get(u.id), vendors.get(u.id)) for u in users]
    summary = {
        "people": len(rows),
        "days_entered": sum(1 for r in rows if r["days"]),
        "drafts": sum(1 for r in rows if r["payslip"] and r["payslip"]["status"] == "draft"),
        "published": sum(1 for r in rows if r["payslip"] and r["payslip"]["status"] in PUBLISHED),
        "needs_setup": sum(1 for r in rows if r["structure_problem"]),
    }
    return jsonify({
        "month": month, "year": year,
        "days_in_month": calendar.monthrange(year, month)[1],
        "companies": list(P.COMPANIES),
        "rows": rows, "summary": summary,
    })


# ---------------------------------------------------------------------------
# Days: save (typed in or confirmed import)
# ---------------------------------------------------------------------------

def _validate_rows(raw_rows, month, year, by_code=False):
    """Validate many rows. Returns (clean_rows, errors) — clean rows only if no errors."""
    if not isinstance(raw_rows, list) or not raw_rows:
        return [], [{"row": None, "message": "Add at least one person's days."}]
    if len(raw_rows) > MAX_ROWS:
        return [], [{"row": None, "message": f"At most {MAX_ROWS} rows at a time."}]
    clean, errors, seen = [], [], set()
    for index, raw in enumerate(raw_rows, start=1):
        label_index = raw.get("_row", index) if isinstance(raw, dict) else index
        if not isinstance(raw, dict):
            errors.append({"row": label_index, "message": "Each row must be an object."})
            continue
        user = None
        if by_code:
            code = str(raw.get("employee_code") or "").strip()
            user = User.query.filter_by(employee_code=code).first() if code else None
            if user is None:
                errors.append({"row": label_index, "employee_code": code, "message": f"Unknown employee code '{code}'."})
                continue
        else:
            try:
                user = db.session.get(User, int(raw.get("user_id")))
            except (TypeError, ValueError):
                user = None
            if user is None:
                errors.append({"row": label_index, "message": "Unknown person."})
                continue
        if user.role != CONTRACT_EMPLOYEE:
            errors.append({"row": label_index, "employee_code": user.employee_code,
                           "message": f"{user.full_name} is not a contract user."})
            continue
        if not user.is_active:
            errors.append({"row": label_index, "employee_code": user.employee_code,
                           "message": f"{user.full_name} is not active."})
            continue
        if not _in_scope(user):
            errors.append({"row": label_index, "employee_code": user.employee_code,
                           "message": f"{user.full_name} is not one of your contract users."})
            continue
        if user.id in seen:
            errors.append({"row": label_index, "employee_code": user.employee_code,
                           "message": f"{user.full_name} appears more than once."})
            continue
        seen.add(user.id)
        slip = Payslip.query.filter_by(user_id=user.id, month=month, year=year).first()
        if slip and slip.status in PUBLISHED:
            errors.append({"row": label_index, "employee_code": user.employee_code,
                           "message": f"{user.full_name}'s payslip for this month is already {slip.status}. "
                                      "Change it from Payslip Management (it keeps a revision)."})
            continue
        try:
            values = _clean_days(raw, month, year)
        except ValueError as exc:
            errors.append({"row": label_index, "employee_code": user.employee_code, "message": str(exc)})
            continue
        clean.append({"user": user, **values})
    return (clean if not errors else []), errors


@bp.put("/days")
@roles_required(*CONTRACT_PAYROLL_ROLES)
def save_days():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"message": "Send the month, year and rows."}), 400
    try:
        month, year = _period()
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    source = "import" if payload.get("source") == "import" else "manual"
    rows, errors = _validate_rows(payload.get("rows"), month, year, by_code=bool(payload.get("by_code")))
    if errors:
        return jsonify({"message": "Fix the highlighted rows; nothing was saved.", "errors": errors}), 400
    actor_id, _ = _actor()
    saved = []
    for row in rows:
        user = row.pop("user")
        record = ContractPayrollDays.query.filter_by(user_id=user.id, month=month, year=year).first()
        before = record.to_dict() if record else None
        if record is None:
            record = ContractPayrollDays(user_id=user.id, month=month, year=year)
            db.session.add(record)
        for key, value in row.items():
            setattr(record, key, value)
        record.source = source
        record.entered_by = actor_id
        record.entered_at = datetime.utcnow()
        db.session.flush()
        P._record_payroll_audit(user.id, actor_id, "contract_days_saved", previous=before, new=record.to_dict())
        saved.append(record.to_dict())
    db.session.commit()
    return jsonify({"message": f"Saved days for {len(saved)} contract user(s).", "saved": saved})


# ---------------------------------------------------------------------------
# Excel template + import (validate only; saving goes through PUT /days)
# ---------------------------------------------------------------------------

@bp.get("/template.xlsx")
@roles_required(*CONTRACT_PAYROLL_ROLES)
def download_template():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.worksheet.datavalidation import DataValidation
    try:
        month, year = _period()
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    query = _scope_query()
    if request.args.get("company"):
        query = query.filter(User.company_name == request.args["company"])
    users = query.order_by(User.full_name.asc()).all()
    days = {d.user_id: d for d in ContractPayrollDays.query.filter(
        ContractPayrollDays.user_id.in_([u.id for u in users] or [0]),
        ContractPayrollDays.month == month, ContractPayrollDays.year == year).all()}

    wb = Workbook()
    ws = wb.active
    ws.title = "Contract days"
    ws.append(TEMPLATE_HEADERS)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0F5FD6")
        cell.alignment = Alignment(vertical="center")
    for user in users:
        d = days.get(user.id)
        # Paid / LOP are optional overrides. Only pre-fill them when they were set to something other
        # than the defaults, so editing "Days worked" alone in Excel never leaves stale Paid/LOP values.
        paid_override = d is not None and d.paid_days != d.days_worked
        lop_override = d is not None and d.lop_days != max(0.0, (d.working_days or 0) - (d.paid_days or 0))
        ws.append([
            user.employee_code, user.full_name,
            d.working_days if d else None, d.days_worked if d else None,
            d.paid_days if paid_override else None, d.lop_days if lop_override else None, d.note if d else None,
        ])
    for column, width in zip("ABCDEFG", (16, 28, 14, 14, 12, 12, 40)):
        ws.column_dimensions[column].width = width
    ws.freeze_panes = "A2"
    numbers = DataValidation(type="decimal", operator="between", formula1="0", formula2="31", allow_blank=True,
                             error="Enter a number of days between 0 and 31.", showErrorMessage=True)
    ws.add_data_validation(numbers)
    numbers.add(f"C2:F{max(2, len(users) + 200)}")
    help_ws = wb.create_sheet("How to fill")
    for line in (
        [f"Contract Payroll — {calendar.month_name[month]} {year}"],
        [],
        ["Employee code", "Keep as is; it identifies the person."],
        ["Working days", f"Required. Days the person was expected to work this month (max {calendar.monthrange(year, month)[1]})."],
        ["Days worked", "Required. Days actually worked (whole or half days)."],
        ["Paid days", "Optional. Leave empty to use Days worked."],
        ["LOP days", "Optional. Leave empty to use Working days − Paid days."],
        ["Note", "Optional. Shown to payroll only."],
        [],
        ["Upload the file on Payroll → Contract Payroll → Import Excel. Every row is checked before anything is saved."],
    ):
        help_ws.append(line)
    help_ws.column_dimensions["A"].width = 18
    help_ws.column_dimensions["B"].width = 90
    stream = io.BytesIO()
    wb.save(stream)
    stream.seek(0)
    from flask import send_file
    return send_file(
        stream, as_attachment=True,
        download_name=f"Contract_Payroll_{year}_{month:02d}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@bp.post("/import")
@roles_required(*CONTRACT_PAYROLL_ROLES)
def import_days():
    """Read an uploaded sheet and check every row. Nothing is saved here: the screen
    shows the result and the person confirms, which calls PUT /days."""
    import openpyxl
    try:
        month, year = P._validate_period({"month": request.form.get("month"), "year": request.form.get("year")})
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    file = request.files.get("file")
    if not file or not file.filename:
        return jsonify({"message": "Choose the Excel file to import."}), 400
    if not file.filename.lower().endswith((".xlsx", ".xlsm")):
        return jsonify({"message": "Upload an .xlsx file (use the template)."}), 400
    try:
        wb = openpyxl.load_workbook(file, data_only=True, read_only=True)
    except Exception:
        return jsonify({"message": "That file could not be read as an Excel workbook."}), 400
    ws = wb.worksheets[0]
    rows_iter = ws.iter_rows(values_only=True)
    header = next(rows_iter, None)
    if not header:
        return jsonify({"message": "The sheet is empty."}), 400
    normalized = [str(h or "").strip().lower() for h in header]
    wanted = {h.lower(): h for h in TEMPLATE_HEADERS}
    missing = [wanted[h] for h in ("employee code", "working days", "days worked") if h not in normalized]
    if missing:
        return jsonify({"message": "The sheet is missing these columns: " + ", ".join(missing) + ". Use the template."}), 400
    index = {name: normalized.index(name) for name in wanted if name in normalized}

    def cell(values, name):
        i = index.get(name)
        return values[i] if i is not None and i < len(values) else None

    raw_rows = []
    for line_no, values in enumerate(rows_iter, start=2):
        if not values or all(v is None or str(v).strip() == "" for v in values):
            continue
        raw_rows.append({
            "_row": line_no,
            "employee_code": str(cell(values, "employee code") or "").strip(),
            "name_in_file": cell(values, "name"),
            "working_days": cell(values, "working days"),
            "days_worked": cell(values, "days worked"),
            "paid_days": cell(values, "paid days"),
            "lop_days": cell(values, "lop days"),
            "note": cell(values, "note"),
        })
    if not raw_rows:
        return jsonify({"message": "No rows with data were found under the header."}), 400
    if len(raw_rows) > MAX_ROWS:
        return jsonify({"message": f"At most {MAX_ROWS} rows can be imported at a time."}), 400

    preview, errors_total = [], 0
    for raw in raw_rows:
        clean, errors = _validate_rows([raw], month, year, by_code=True)
        item = {
            "row": raw["_row"],
            "employee_code": raw["employee_code"],
            "name_in_file": raw["name_in_file"],
            "errors": [e["message"] for e in errors],
        }
        if clean:
            user = clean[0].pop("user")
            item.update({"user_id": user.id, "full_name": user.full_name, **clean[0]})
        else:
            item.update({k: raw.get(k) for k in ("working_days", "days_worked", "paid_days", "lop_days", "note")})
        errors_total += len(item["errors"])
        preview.append(item)
    codes = [p["employee_code"] for p in preview if p["employee_code"]]
    for item in preview:
        if item["employee_code"] and codes.count(item["employee_code"]) > 1:
            item["errors"].append("This employee code appears more than once in the file.")
            errors_total += 1
    return jsonify({
        "month": month, "year": year, "rows": preview,
        "valid": errors_total == 0, "error_count": errors_total,
    })


# ---------------------------------------------------------------------------
# Generate drafts + publish
# ---------------------------------------------------------------------------

def _selected_users(payload):
    raw_ids = payload.get("user_ids")
    query = _scope_query()
    if raw_ids is not None:
        if not isinstance(raw_ids, list) or not raw_ids or len(raw_ids) > MAX_ROWS:
            raise ValueError("Select at least one contract user.")
        try:
            ids = {int(v) for v in raw_ids if not isinstance(v, bool)}
        except (TypeError, ValueError):
            raise ValueError("Contract user IDs must be integers.")
        users = query.filter(User.id.in_(ids)).all()
        if len(users) != len(ids):
            raise ValueError("One or more selected people are not contract users you can prepare payroll for.")
        return users
    company = payload.get("company")
    if company:
        query = query.filter(User.company_name == company)
    return query.order_by(User.full_name.asc()).all()


@bp.post("/generate")
@roles_required(*CONTRACT_PAYROLL_ROLES)
def generate_drafts():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"message": "Send the month and year."}), 400
    try:
        month, year = _period()
        users = _selected_users(payload)
    except ValueError as exc:
        return jsonify({"message": str(exc)}), 400
    actor_id, _ = _actor()
    generated, skipped = [], []
    for user in users:
        def skip(reason):
            skipped.append({"user_id": user.id, "employee_code": user.employee_code,
                            "full_name": user.full_name, "reason": reason})
        days = ContractPayrollDays.query.filter_by(user_id=user.id, month=month, year=year).first()
        if days is None:
            skip("Enter this month's days first.")
            continue
        problem = _structure_problem(user)
        if problem:
            skip(problem)
            continue
        payslip = Payslip.query.filter_by(user_id=user.id, month=month, year=year).first()
        if payslip and payslip.status in PUBLISHED:
            skip(f"Already {payslip.status}; change it from Payslip Management (keeps a revision).")
            continue
        savepoint = db.session.begin_nested()
        try:
            preview = P._preview_payload_for_user(
                user, month, year, attendance=_attendance_from_days(days, month, year),
            )
            prior = P._payslip_snapshot(payslip) if payslip and payslip.id else None
            if payslip is None:
                payslip = Payslip(user_id=user.id, month=month, year=year)
                db.session.add(payslip)
            P._apply_payslip_payload(payslip, preview, user)
            payslip.template_snapshot = preview["template_snapshot"]
            payslip.status = "draft"
            payslip.generated_by = actor_id
            payslip.generated_at = datetime.utcnow()
            db.session.flush()
            P._generate_record_pdf(payslip)
            P._record_revision(payslip, actor_id, "generated" if prior else "created", prior)
            P._record_payroll_audit(
                user.id, actor_id, "contract_payslip_generated",
                previous=prior, new=P._payslip_snapshot(payslip), payslip_id=payslip.id,
            )
            savepoint.commit()
            generated.append({"user_id": user.id, "payslip_id": payslip.id, "full_name": user.full_name,
                              "net_pay": payslip.net_pay})
        except (ValueError, OSError) as exc:
            savepoint.rollback()
            skip(str(exc) if isinstance(exc, ValueError) else "The PDF could not be created.")
        except (IntegrityError, SQLAlchemyError):
            savepoint.rollback()
            current_app.logger.exception("Contract payslip generation failed for user %s", user.id)
            skip("Could not save this payslip.")
    db.session.commit()
    return jsonify({
        "message": f"Generated {len(generated)} draft payslip(s); {len(skipped)} skipped. Nothing was published.",
        "generated": generated, "skipped": skipped,
    })


@bp.post("/publish")
@roles_required(*CONTRACT_PAYROLL_ROLES)
def publish_selected():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"message": "Select the payslips to publish."}), 400
    raw_ids = payload.get("payslip_ids")
    if not isinstance(raw_ids, list) or not raw_ids or len(raw_ids) > MAX_ROWS:
        return jsonify({"message": "Select at least one payslip to publish."}), 400
    try:
        ids = {int(v) for v in raw_ids if not isinstance(v, bool)}
    except (TypeError, ValueError):
        return jsonify({"message": "Payslip IDs must be integers."}), 400
    actor_id, _ = _actor()
    published, skipped = [], []
    for payslip in Payslip.query.filter(Payslip.id.in_(ids)).all():
        user = db.session.get(User, payslip.user_id)
        if not _in_scope(user):
            skipped.append({"payslip_id": payslip.id, "reason": "Not a contract user you can publish for."})
            continue
        if payslip.status != "draft":
            skipped.append({"payslip_id": payslip.id, "full_name": user.full_name,
                            "reason": f"Already {payslip.status}."})
            continue
        error = P._publish_payslip_record(payslip, actor_id)
        if error:
            skipped.append({"payslip_id": payslip.id, "full_name": user.full_name, "reason": error})
            continue
        published.append({"payslip_id": payslip.id, "full_name": user.full_name})
    missing = ids - {p["payslip_id"] for p in published} - {s["payslip_id"] for s in skipped}
    for payslip_id in missing:
        skipped.append({"payslip_id": payslip_id, "reason": "Payslip not found."})
    db.session.commit()
    for item in published:
        payslip = db.session.get(Payslip, item["payslip_id"])
        try:
            P.send_push(
                payslip.user_id,
                "Payslip published",
                f"Your payslip for {calendar.month_name[payslip.month]} {payslip.year} is ready.",
                {"type": "payslip", "payslip_id": str(payslip.id)},
            )
        except Exception:  # a notification problem must never undo the publish
            current_app.logger.warning("Payslip push notification failed for payslip %s", payslip.id)
    return jsonify({
        "message": f"Published {len(published)} payslip(s); {len(skipped)} skipped.",
        "published": published, "skipped": skipped,
    })
