from io import BytesIO
from datetime import datetime, timezone
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.graphics.shapes import Drawing, Rect, String

from app.utils.polls import poll_status


IST = ZoneInfo("Asia/Kolkata")
NAVY = colors.HexColor("#142b4a")
ORANGE = colors.HexColor("#ff7a00")


def _time_label(value):
    if not value:
        return "No Expiry" if value is None else "—"
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(IST).strftime("%d %b %Y, %I:%M %p IST")


def _safe(value):
    return escape(str(value if value not in (None, "") else "—"))


def _chart(options):
    row_height = max(6, min(14, 220 / max(len(options), 1)))
    chart = Drawing(186 * mm, 28 + row_height * len(options))
    max_votes = max((item["votes"] for item in options), default=0) or 1
    for index, option in enumerate(options):
        y = chart.height - 18 - (index * row_height)
        label = option["label"]
        if len(label) > 28:
            label = label[:25] + "..."
        chart.add(String(0, y, label, fontName="Helvetica", fontSize=7 if row_height < 9 else 8))
        chart.add(Rect(
            80 * mm,
            y - 2,
            74 * mm * option["votes"] / max_votes,
            max(3, row_height - 5),
            fillColor=ORANGE,
            strokeColor=None,
        ))
        chart.add(String(
            158 * mm,
            y,
            f'{option["votes"]} ({option["percentage"]}%)',
            fontName="Helvetica",
            fontSize=7,
            fillColor=NAVY,
        ))
    return chart


def generate_poll_results_pdf(poll, statistics, options, responses, generated_at):
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=13 * mm,
        bottomMargin=13 * mm,
        title=poll.title,
        author="AnametaIOT HRMS",
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="PollTitle",
        parent=styles["Title"],
        textColor=NAVY,
        alignment=TA_CENTER,
        fontSize=17,
        leading=21,
        spaceAfter=5,
    ))
    styles.add(ParagraphStyle(
        name="PollSection",
        parent=styles["Heading2"],
        textColor=NAVY,
        fontSize=11,
        leading=14,
        spaceBefore=9,
        spaceAfter=5,
    ))
    styles.add(ParagraphStyle(
        name="PollCell",
        parent=styles["BodyText"],
        fontSize=7,
        leading=9,
        wordWrap="CJK",
    ))
    story = [
        Paragraph(_safe(poll.title), styles["PollTitle"]),
        Paragraph(f"Report generated: {_time_label(generated_at)}", styles["Normal"]),
        Spacer(1, 7),
    ]
    description = poll.description or "No description provided."
    story.extend([
        Paragraph(f"<b>Description:</b> {_safe(description)}", styles["BodyText"]),
        Paragraph(
            f"<b>Created:</b> {_time_label(poll.created_at)}"
            f"&nbsp;&nbsp; <b>Published:</b> {_time_label(poll.published_at) if poll.published_at else 'Not published'}",
            styles["BodyText"],
        ),
        Paragraph(
            f"<b>Closes:</b> {_time_label(poll.end_at)}"
            f"&nbsp;&nbsp; <b>Status:</b> {_safe(poll_status(poll))}",
            styles["BodyText"],
        ),
        Spacer(1, 8),
        Paragraph("Participation Summary", styles["PollSection"]),
    ])
    summary = [
        ["Total eligible employees", str(statistics["eligible_employees"]),
         "Total votes received", str(statistics["total_votes"])],
        ["Employees not voted", str(statistics["not_voted"]),
         "Participation", f'{statistics["participation_percentage"]}%'],
    ]
    summary_table = Table(summary, colWidths=[48 * mm, 38 * mm, 48 * mm, 38 * mm])
    summary_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f4f6f8")),
        ("TEXTCOLOR", (0, 0), (-1, -1), NAVY),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d9dee5")),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.extend([summary_table, Paragraph("Option Results", styles["PollSection"])])
    option_rows = [["Option", "Votes", "Percentage"]]
    option_rows.extend([
        [Paragraph(_safe(item["label"]), styles["PollCell"]), str(item["votes"]), f'{item["percentage"]}%']
        for item in options
    ])
    option_table = Table(option_rows, colWidths=[120 * mm, 30 * mm, 30 * mm], repeatRows=1)
    option_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d9dee5")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8f9fb")]),
        ("ALIGN", (1, 1), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([
        option_table,
        Paragraph("Vote Distribution", styles["PollSection"]),
        _chart(options),
        Paragraph("Individual Employee Responses", styles["PollSection"]),
    ])
    if responses:
        response_rows = [[
            "Employee ID",
            "Employee Name",
            "Department",
            "Selected Option",
            "Comment",
            "Voting Date and Time",
        ]]
        response_rows.extend([
            [
                Paragraph(_safe(item["employee_id"]), styles["PollCell"]),
                Paragraph(_safe(item["employee_name"]), styles["PollCell"]),
                Paragraph(_safe(item["department"]), styles["PollCell"]),
                Paragraph(_safe(item["selected_option"]), styles["PollCell"]),
                Paragraph(_safe(item["comment"]), styles["PollCell"]),
                Paragraph(_safe(_time_label(item["voted_at"])), styles["PollCell"]),
            ]
            for item in responses
        ])
        response_table = Table(
            response_rows,
            colWidths=[20 * mm, 31 * mm, 27 * mm, 32 * mm, 36 * mm, 34 * mm],
            repeatRows=1,
            splitByRow=1,
        )
        response_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d9dee5")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8f9fb")]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("PADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(response_table)
    else:
        story.append(Paragraph("No responses have been submitted.", styles["BodyText"]))
    document.build(story)
    output.seek(0)
    return output
