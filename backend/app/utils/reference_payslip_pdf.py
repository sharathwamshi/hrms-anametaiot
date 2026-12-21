import os
import calendar
from pathlib import Path

import reportlab
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.lib import colors

from app.utils.number_to_words import number_to_words_inr


PAGE_WIDTH, PAGE_HEIGHT = A4
FONT_REGULAR = "PayslipSans"
FONT_BOLD = "PayslipSans-Bold"
FONT_ITALIC = "PayslipSans-Italic"
FONT_BOLD_ITALIC = "PayslipSans-BoldItalic"
_FONT_DIR = Path(reportlab.__file__).resolve().parent / "fonts"
for _font_name, _font_file in (
    (FONT_REGULAR, "Vera.ttf"),
    (FONT_BOLD, "VeraBd.ttf"),
    (FONT_ITALIC, "VeraIt.ttf"),
    (FONT_BOLD_ITALIC, "VeraBI.ttf"),
):
    if _font_name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(_font_name, str(_FONT_DIR / _font_file)))
pdfmetrics.registerFontFamily(
    FONT_REGULAR,
    normal=FONT_REGULAR,
    bold=FONT_BOLD,
    italic=FONT_ITALIC,
    boldItalic=FONT_BOLD_ITALIC,
)
MONTHS = (
    "", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)


def _hex(value, fallback):
    try:
        return colors.HexColor(value)
    except (TypeError, ValueError):
        return colors.HexColor(fallback)


def _inr(value):
    amount = f"{float(value or 0):.2f}"
    whole, paise = amount.split(".")
    if len(whole) > 3:
        tail, head = whole[-3:], whole[:-3]
        groups = []
        while head:
            groups.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join(groups + [tail])
    return f"{whole}.{paise}"


def _draw_rupee(c, x, y, size, color):
    c.saveState()
    c.setStrokeColor(color)
    c.setLineWidth(max(0.7, size * 0.075))
    c.setLineCap(1)
    c.line(x, y + size, x + size * 0.72, y + size)
    c.line(x, y + size * 0.78, x + size * 0.66, y + size * 0.78)
    path = c.beginPath()
    path.moveTo(x + size * 0.08, y + size * 0.82)
    path.curveTo(x + size * 0.65, y + size * 0.82, x + size * 0.58, y + size * 0.48, x + size * 0.08, y + size * 0.48)
    path.lineTo(x + size * 0.62, y)
    c.drawPath(path, stroke=1, fill=0)
    c.restoreState()


def _draw_amount(c, right_x, y, value, *, size=8, color=colors.black, zero_as_dash=False):
    if zero_as_dash and float(value or 0) == 0:
        c.setFillColor(color)
        c.setFont(FONT_REGULAR, size)
        c.drawRightString(right_x, y, "-")
        return
    text = _inr(value)
    text_width = stringWidth(text, FONT_REGULAR, size)
    symbol_width = size * 0.82
    symbol_x = right_x - text_width - symbol_width - 3
    _draw_rupee(c, symbol_x, y, size * 0.8, color)
    c.setFillColor(color)
    c.setFont(FONT_REGULAR, size)
    c.drawString(symbol_x + symbol_width + 2, y, text)


def _wrap(text, max_width, font, size):
    words = str(text or "—").split()
    lines, line = [], ""
    for word in words:
        candidate = f"{line} {word}".strip()
        if line and stringWidth(candidate, font, size) > max_width:
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    return lines


def _draw_wrapped(c, text, x, y, width, font=FONT_REGULAR, size=8, leading=10, max_lines=3):
    c.setFont(font, size)
    lines = _wrap(text, width, font, size)[:max_lines]
    for line in lines:
        c.drawString(x, y, line)
        y -= leading
    return y


def _logo_path(template):
    value = str(template.get("logo_path") or "")
    app_dir = Path(__file__).resolve().parents[1]
    if value.startswith("assets/"):
        path = (app_dir / value).resolve()
        return str(path) if path.is_relative_to(app_dir.resolve()) else None
    if value.startswith("uploads/"):
        from flask import current_app

        folder = Path(current_app.config["PAYSLIP_TEMPLATE_FOLDER"]).resolve()
        path = (folder / value).resolve()
        return str(path) if path.is_relative_to(folder) else None
    return None


def _draw_logo(c, template, x, y, width, height):
    path = _logo_path(template)
    if not path or not os.path.isfile(path):
        return
    image = ImageReader(path)
    c.drawImage(image, x, y, width, height, preserveAspectRatio=True, anchor="c", mask="auto")


def _component_table(
    c, x, top, width, title, entries, total, primary, accent, *,
    variant="plain", max_height=235, row_count=None, salary_component_percentages=None,
):
    entries = list(entries or [])
    title_height, column_header_height, total_height = 24, 20, 26
    row_count = max(len(entries), row_count or 0)
    row_height = min(
        26,
        max(
            17,
            (max_height - title_height - column_header_height - total_height)
            / max(1, row_count),
        ),
    )
    label_width = width * 0.64
    value_width = width - label_width
    title_color = primary if title == "EARNINGS" else accent
    column_top = top - title_height
    data_top = column_top - column_header_height
    bottom = data_top - row_height * row_count - total_height
    body_rows_bottom = data_top - row_height * len(entries)
    total_top = bottom + total_height
    grid_color = (
        colors.HexColor("#AAB7C5") if variant == "vkalpa"
        else colors.HexColor("#AEB6C2")
    )

    if variant == "vkalpa":
        title_fill = (
            colors.HexColor("#EAF3FC") if title == "EARNINGS"
            else colors.HexColor("#FFF0EE")
        )
        title_text = primary if title == "EARNINGS" else colors.HexColor("#A52B2B")
        c.setFillColor(title_fill)
        c.rect(x + 1, column_top, width - 2, title_height, fill=1, stroke=0)
        c.setFillColor(title_fill)
        c.rect(x + 1, data_top, width - 2, column_header_height, fill=1, stroke=0)
        c.setFillColor(title_text)
        c.setFont(FONT_BOLD, 10)
        c.drawString(x + 10, top - 17, title)
    else:
        c.setFillColor(title_color)
        c.rect(x, column_top, width, title_height, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(FONT_BOLD, 10)
        c.drawString(x + 9, top - 17, title)
        c.setFillColor(colors.HexColor("#F3F6F8"))
        c.rect(x + 1, data_top, width - 2, column_header_height, fill=1, stroke=0)

    column_text_color = (
        (primary if title == "EARNINGS" else colors.HexColor("#A52B2B"))
        if variant == "vkalpa" else colors.HexColor("#334155")
    )
    c.setFillColor(column_text_color)
    c.setFont(FONT_BOLD, 9)
    c.drawCentredString(x + label_width / 2, data_top + 6, "Component")
    c.drawCentredString(
        x + label_width + value_width / 2,
        data_top + 6,
        "Amount",
    )
    c.setStrokeColor(grid_color)
    c.setLineWidth(1.25)
    c.line(x + 1, data_top, x + width - 1, data_top)

    y = data_top
    for item in entries:
        row_bottom = y - row_height
        c.setFillColor(colors.white)
        c.rect(x + 1, row_bottom, width - 2, row_height, fill=1, stroke=0)
        c.setStrokeColor(grid_color)
        c.setLineWidth(1.25)
        c.line(x + 1, row_bottom, x + width - 1, row_bottom)

        if item is not None:
            c.setFillColor(colors.HexColor("#1F2937"))
            label_font = FONT_BOLD
            label = item.get("name")
            component_rate = (salary_component_percentages or {}).get(
                str(label or "").strip().casefold(),
            )
            rate_percentage = (
                component_rate.get("percentage")
                if isinstance(component_rate, dict)
                else None
            )
            rate_basis = (
                component_rate.get("basis")
                if isinstance(component_rate, dict)
                else None
            )
            show_component_rate = rate_percentage is not None
            label_size = 9
            label_leading = 10
            label_lines = _wrap(label, label_width - 16, label_font, label_size)
            if show_component_rate:
                label_lines = label_lines[:1]
                label_y = row_bottom + row_height - label_size - 3
            else:
                label_lines = label_lines[:2]
                label_y = (
                    row_bottom
                    + (row_height + (len(label_lines) - 1) * label_leading - label_size) / 2
                )
            if len(_wrap(label, label_width - 16, label_font, label_size)) > 2 and label_lines:
                last_line = label_lines[-1]
                while last_line and stringWidth(
                    f"{last_line}...",
                    label_font,
                    label_size,
                ) > label_width - 16:
                    last_line = last_line[:-1]
                label_lines[-1] = f"{last_line.rstrip()}..."
            c.setFont(label_font, label_size)
            for line_index, line in enumerate(label_lines):
                c.drawString(x + 8, label_y - line_index * label_leading, line)
            if show_component_rate:
                c.setFillColor(colors.HexColor("#1F2937"))
                c.setFont(FONT_REGULAR, 7.5)
                rate_text = (
                    f"{float(rate_percentage):g}% of {rate_basis}"
                    if rate_basis
                    else f"{float(rate_percentage):g}%"
                )
                c.drawString(x + 8, row_bottom + 3, rate_text)
            c.setFont(FONT_REGULAR, 9)
            _draw_amount(
                c,
                x + width - 8,
                row_bottom + (row_height - 9) / 2,
                item.get("amount"),
                size=9,
                zero_as_dash=True,
            )
        y = row_bottom

    spacer_height = body_rows_bottom - total_top
    if spacer_height > 0:
        c.setFillColor(colors.white)
        c.rect(x + 1, total_top, width - 2, spacer_height, fill=1, stroke=0)
        c.setStrokeColor(grid_color)
        c.setLineWidth(1.25)
        c.line(x + 1, total_top, x + width - 1, total_top)

    c.setFillColor(colors.HexColor("#E8F0F5") if variant == "acknowledger" else (
        colors.HexColor("#E7F5E9") if variant == "vkalpa" and title == "EARNINGS" else (
            colors.HexColor("#FCE9E8") if variant == "vkalpa" else colors.white
        )
    ))
    c.rect(x + 1, bottom + 1, width - 2, total_height - 1, fill=1, stroke=0)
    c.setFillColor(primary if title == "EARNINGS" else (
        colors.HexColor("#A52B2B") if variant == "vkalpa" else accent
    ))
    c.setFont(FONT_BOLD, 10)
    c.drawString(
        x + 8,
        bottom + 8,
        "TOTAL EARNINGS" if title == "EARNINGS" else "TOTAL DEDUCTIONS",
    )
    _draw_amount(c, x + width - 8, bottom + 8, total, size=10, color=primary if title == "EARNINGS" else accent)

    c.setStrokeColor(grid_color)
    c.setLineWidth(0.65)
    boundary = x + label_width
    c.line(boundary, bottom, boundary, total_top)
    c.line(boundary, body_rows_bottom, boundary, column_top)
    c.setStrokeColor(
        colors.HexColor("#CADBED") if variant == "vkalpa" else primary
    )
    c.setLineWidth(1.5)
    if variant == "vkalpa":
        c.roundRect(x, bottom, width, top - bottom, 7, fill=0, stroke=1)
    else:
        c.rect(x, bottom, width, top - bottom, fill=0, stroke=1)
    return bottom


def _employee_details(employee, working, paid, lop, month, year):
    left = [
        ("Employee Name", employee.get("full_name")),
        ("Employee ID", employee.get("employee_code")),
        ("Employment Type", employee.get("employment_type")),
        ("Designation", employee.get("designation")),
        ("Department", employee.get("department")),
        ("Date of Joining", employee.get("date_of_joining")),
        ("Location", employee.get("location")),
        ("PAN", employee.get("pan")),
    ]
    last_day = calendar.monthrange(year, month)[1]
    payroll_cycle = (
        f"01-{month:02d}-{year % 100:02d} to "
        f"{last_day:02d}-{month:02d}-{year % 100:02d}"
    )
    right = [
        ("Total Working Days", working),
        ("Payroll Cycle", payroll_cycle),
        ("LOP", lop),
        ("Total Paid Days", paid),
        ("PF Number", employee.get("pf_number")),
        ("UAN", employee.get("uan_number") or employee.get("uan")),
        ("Bank Name", employee.get("bank_name")),
        ("A/C Number", employee.get("bank_account_number")),
    ]
    return left, right


def _draw_details(c, employee, working, paid, lop, primary, variant, month, year, top=640):
    x, width = 20, PAGE_WIDTH - 40
    left, right = _employee_details(
        employee, working, paid, lop, month, year,
    )
    rows = max(len(left), len(right), 9)
    row_height = 12
    height = rows * row_height + 18
    bottom = top - height

    if variant == "ana_meta_iot":
        c.setFillColor(colors.HexColor("#F3F3F3"))
        c.roundRect(x, bottom, width, height, 12, fill=1, stroke=0)
    elif variant == "acknowledger_first":
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#A8B0B9"))
        c.setLineWidth(1)
        c.roundRect(x, bottom, width, height, 13, fill=1, stroke=1)
    else:
        c.setFillColor(colors.HexColor("#F1F6FC"))
        c.setStrokeColor(colors.HexColor("#DFE7F1"))
        c.roundRect(x, bottom, width, height, 8, fill=1, stroke=1)
    c.setStrokeColor(primary)
    c.setLineWidth(1)
    c.line(PAGE_WIDTH / 2, bottom + 10, PAGE_WIDTH / 2, top - 10)

    c.setFont(FONT_REGULAR, 8.3)
    for column, items in enumerate((left, right)):
        row_step = row_height * (rows - 1) / max(len(items) - 1, 1)
        for index, (label, value) in enumerate(items):
            y = top - 14 - index * row_step
            start_x = x + 24 if column == 0 else PAGE_WIDTH / 2 + 22
            c.setFillColor(primary)
            c.setFont(FONT_BOLD, 8.1)
            c.drawString(start_x, y, str(label)[:24])
            c.setFillColor(colors.HexColor("#334155"))
            c.setFont(FONT_REGULAR, 8.2)
            c.drawString(start_x + 112, y, ":")
            _draw_wrapped(c, value, start_x + 126, y, 122, size=8.1, leading=9, max_lines=1)
    return bottom


def _draw_ana_header(c, template, month, year):
    primary = _hex(template.get("primary_color"), "#1A00B5")
    accent = _hex(template.get("accent_color"), "#FF7618")
    c.setFillColor(colors.white)
    c.rect(0, PAGE_HEIGHT - 150, PAGE_WIDTH, 150, fill=1, stroke=0)
    _draw_logo(c, template, 26, PAGE_HEIGHT - 132, 255, 112)
    c.setFillColor(accent)
    p = c.beginPath()
    p.moveTo(330, PAGE_HEIGHT - 150)
    p.lineTo(PAGE_WIDTH, PAGE_HEIGHT - 150)
    p.lineTo(PAGE_WIDTH, PAGE_HEIGHT)
    p.lineTo(392, PAGE_HEIGHT)
    p.close()
    c.drawPath(p, fill=1, stroke=0)
    c.setFillColor(primary)
    p = c.beginPath()
    p.moveTo(344, PAGE_HEIGHT - 150)
    p.lineTo(PAGE_WIDTH, PAGE_HEIGHT - 150)
    p.lineTo(PAGE_WIDTH, PAGE_HEIGHT)
    p.lineTo(407, PAGE_HEIGHT)
    p.close()
    c.drawPath(p, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(FONT_BOLD, 26)
    c.drawString(392, PAGE_HEIGHT - 55, "PAYSLIP")
    c.setFont(FONT_BOLD, 12)
    c.drawString(392, PAGE_HEIGHT - 87, "For the Month of")
    c.setFillColor(accent)
    c.drawString(392, PAGE_HEIGHT - 111, f"{MONTHS[month]} {year}")
    return primary, accent


def _draw_acknowledger_header(c, template, month, year):
    primary = _hex(template.get("primary_color"), "#16325C")
    accent = _hex(template.get("accent_color"), "#00867F")
    _draw_logo(c, template, 22, PAGE_HEIGHT - 132, 285, 100)
    c.setStrokeColor(colors.HexColor("#A9B2BC"))
    c.setLineWidth(1)
    c.line(332, PAGE_HEIGHT - 18, 332, PAGE_HEIGHT - 132)
    c.setFillColor(colors.HexColor("#111827"))
    c.setFont(FONT_BOLD, 9.5)
    c.drawString(350, PAGE_HEIGHT - 35, template.get("company_name") or "Acknowledger First Pvt Ltd")
    _draw_wrapped(c, template.get("address"), 350, PAGE_HEIGHT - 53, PAGE_WIDTH - 370, size=8.5, leading=13, max_lines=7)
    c.setFillColor(primary)
    c.rect(0, PAGE_HEIGHT - 203, PAGE_WIDTH, 31, fill=1, stroke=0)
    c.setFillColor(accent)
    p = c.beginPath()
    p.moveTo(216, PAGE_HEIGHT - 197)
    p.lineTo(379, PAGE_HEIGHT - 197)
    p.lineTo(360, PAGE_HEIGHT - 165)
    p.lineTo(235, PAGE_HEIGHT - 165)
    p.close()
    c.drawPath(p, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(FONT_BOLD, 18)
    c.drawCentredString(PAGE_WIDTH / 2, PAGE_HEIGHT - 187, "PAYSLIP")
    c.setFillColor(primary)
    c.setFont(FONT_BOLD, 12)
    c.drawCentredString(PAGE_WIDTH / 2, PAGE_HEIGHT - 218, f"For The Month Of {MONTHS[month]} {year}")
    return primary, accent


def _draw_vkalpa_header(c, template, month, year):
    primary = _hex(template.get("primary_color"), "#073568")
    accent = _hex(template.get("accent_color"), "#F5C400")
    header_path = _logo_path({"logo_path": "assets/payslip_templates/vkalpa_payslip_header.png"})
    if not header_path or not os.path.isfile(header_path):
        raise FileNotFoundError("Vkalpa payslip header artwork is missing")
    image = ImageReader(header_path)
    image_width, image_height = image.getSize()
    scale = PAGE_WIDTH / image_width
    header_height = image_height * scale
    c.drawImage(
        image, 0, PAGE_HEIGHT - header_height,
        width=PAGE_WIDTH, height=header_height, mask="auto",
    )

    c.setFillColor(primary)
    c.setFont(FONT_BOLD, 9.5)
    c.drawString(
        181 * scale, PAGE_HEIGHT - 721 * scale,
        f"FOR THE MONTH OF {MONTHS[month].upper()}",
    )
    c.setFillColor(colors.white)
    c.setFont(FONT_BOLD, 10)
    last_day = calendar.monthrange(year, month)[1]
    c.drawString(
        1205 * scale, PAGE_HEIGHT - 705 * scale,
        f"01 {MONTHS[month][:3]} {year} - {last_day:02d} {MONTHS[month][:3]} {year}",
    )
    return primary, accent, header_height


def generate_reference_payslip_pdf(
    output_path, *, template, employee_info, month, year, earnings, deductions,
    days_present, days_on_leave, lop_days, total_working_days, total_paid_days,
    gross_earnings, total_deductions, net_pay,
):
    layout = template.get("layout_key")
    if hasattr(output_path, "write"):
        c = canvas.Canvas(output_path, pagesize=A4)
    else:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        c = canvas.Canvas(output_path, pagesize=A4)
    if layout == "ana_meta_iot":
        primary, accent = _draw_ana_header(c, template, month, year)
        variant = "ana_meta_iot"
        details_top = PAGE_HEIGHT - 198
        tables_top = details_top - 148
    elif layout == "acknowledger_first":
        primary, accent = _draw_acknowledger_header(c, template, month, year)
        variant = "acknowledger"
        details_top = PAGE_HEIGHT - 238
        tables_top = details_top - 150
    elif layout == "vkalpa_innovations":
        primary, accent, header_height = _draw_vkalpa_header(c, template, month, year)
        variant = "vkalpa"
        details_top = PAGE_HEIGHT - header_height - 18
        tables_top = details_top - 150
    else:
        raise ValueError(f"Unknown payslip layout: {layout}")

    details_bottom = _draw_details(
        c, employee_info, total_working_days, total_paid_days, lop_days,
        primary, variant, month, year, top=details_top,
    )
    tables_top = min(tables_top, details_bottom - 15)
    c.setFillColor(primary)
    c.setFont(FONT_BOLD, 8)
    c.drawString(20, tables_top + 6, "SALARY STRUCTURE")
    gap = 18
    table_width = (PAGE_WIDTH - 40 - gap) / 2
    component_row_count = max(len(earnings or []), len(deductions or []))
    earnings_bottom = _component_table(
        c, 20, tables_top, table_width, "EARNINGS", earnings, gross_earnings,
        primary, accent, variant=variant,
        row_count=component_row_count,
        salary_component_percentages=(employee_info or {}).get("salary_component_percentages"),
    )
    deductions_bottom = _component_table(
        c, 20 + table_width + gap, tables_top, table_width, "DEDUCTIONS", deductions, total_deductions,
        primary, accent, variant=variant,
        row_count=component_row_count,
        salary_component_percentages=(employee_info or {}).get("salary_component_percentages"),
    )
    table_bottom = min(earnings_bottom, deductions_bottom)
    words = number_to_words_inr(net_pay)

    if variant == "ana_meta_iot":
        net_y = table_bottom - 86
        net_x = 28
        net_width = PAGE_WIDTH - 56
        c.setFillColor(primary)
        c.roundRect(net_x, net_y, net_width, 78, 13, fill=1, stroke=0)
        c.setFillColor(accent)
        c.circle(63, net_y + 39, 23, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(FONT_BOLD, 18)
        _draw_rupee(c, 56, net_y + 30, 13, colors.white)
        c.setFont(FONT_BOLD, 9.5)
        c.drawString(100, net_y + 55, "Net Pay (A-B)")
        c.setFont(FONT_BOLD, 20)
        _draw_amount(c, PAGE_WIDTH - 44, net_y + 43, net_pay, size=18, color=colors.white)
        c.setFont(FONT_BOLD, 7.5)
        c.drawString(100, net_y + 23, "Amount in Words:")
        _draw_wrapped(c, words, 184, net_y + 23, PAGE_WIDTH - 230, size=7.5, leading=9, max_lines=2)
        c.setFillColor(accent)
        c.setFont(FONT_BOLD, 9)
        c.drawString(net_x, net_y - 15, "Note*")
        c.setFillColor(colors.black)
        _draw_wrapped(
            c,
            "This is a system generated payslip and does not require any seal or signature.",
            net_x + 38,
            net_y - 15,
            net_width - 38,
            size=8.3,
            leading=10,
            max_lines=2,
        )
        c.setFont(FONT_BOLD, 8.5)
        c.drawCentredString(PAGE_WIDTH / 2, 24, template.get("address") or "")
    elif variant == "acknowledger":
        net_y = table_bottom - 71
        c.setFillColor(primary)
        c.roundRect(20, net_y, PAGE_WIDTH - 40, 62, 12, fill=1, stroke=0)
        c.setFillColor(accent)
        c.circle(57, net_y + 31, 23, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(FONT_BOLD, 18)
        _draw_rupee(c, 50, net_y + 23, 13, colors.white)
        c.setFillColor(colors.white)
        c.setFont(FONT_BOLD, 12)
        c.drawString(95, net_y + 39, "NET PAY")
        c.drawString(95, net_y + 22, "(A-B)")
        c.setFillColor(colors.HexColor("#61F065"))
        c.setFont(FONT_BOLD, 22)
        _draw_amount(c, PAGE_WIDTH / 2 + 55, net_y + 34, net_pay, size=18, color=colors.HexColor("#61F065"))
        c.setStrokeColor(colors.white)
        c.line(PAGE_WIDTH / 2 + 66, net_y + 10, PAGE_WIDTH / 2 + 66, net_y + 52)
        c.setFillColor(colors.white)
        c.setFont(FONT_BOLD, 8)
        c.drawString(PAGE_WIDTH / 2 + 78, net_y + 41, "AMOUNT IN WORDS")
        _draw_wrapped(c, words, PAGE_WIDTH / 2 + 78, net_y + 26, PAGE_WIDTH / 2 - 100, size=7.3, leading=9, max_lines=2)
        c.setFillColor(accent)
        c.setFont(FONT_BOLD, 9)
        c.drawCentredString(PAGE_WIDTH / 2, net_y - 24, "This is a system generated payslip & does not require any seal or signature.")
    else:
        net_y = table_bottom - 77
        c.setFillColor(primary)
        c.roundRect(20, net_y, PAGE_WIDTH - 40, 68, 10, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(FONT_BOLD, 15)
        c.drawString(82, net_y + 42, "NET PAY")
        c.setFont(FONT_REGULAR, 9)
        c.drawString(82, net_y + 26, "(Total Earnings - Total Deductions)")
        c.setStrokeColor(colors.white)
        c.line(PAGE_WIDTH / 2 + 8, net_y + 10, PAGE_WIDTH / 2 + 8, net_y + 58)
        c.setFillColor(colors.HexColor("#83E385"))
        c.setFont(FONT_BOLD, 20)
        _draw_amount(c, PAGE_WIDTH - 40, net_y + 38, net_pay, size=20, color=colors.HexColor("#83E385"))
        c.setFillColor(colors.white)
        c.setFont(FONT_REGULAR, 7.5)
        _draw_wrapped(c, f"({words})", PAGE_WIDTH / 2 + 27, net_y + 22, PAGE_WIDTH / 2 - 60, size=7.5, leading=9, max_lines=2)
        c.setFillColor(colors.HexColor("#EEF4FA"))
        c.roundRect(20, net_y - 50, 365, 39, 8, fill=1, stroke=0)
        c.setFillColor(primary)
        c.setFont(FONT_BOLD, 9)
        c.drawString(36, net_y - 26, "Note")
        _draw_wrapped(c, "This is a system generated payslip and does not require a signature.", 36, net_y - 40, 335, size=7.5, leading=9, max_lines=1)

    c.showPage()
    c.save()
    if hasattr(output_path, "seek"):
        output_path.seek(0)
    return output_path
