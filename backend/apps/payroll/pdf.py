"""ReportLab A4 PDF salary slip and salary advance receipt generators."""
import io
import logging
from decimal import Decimal
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from .models import EmployeeAdvance, PayrollRecord

logger = logging.getLogger(__name__)

_FONT_REGULAR = "Helvetica"
_FONT_BOLD = "Helvetica-Bold"
_FONT_ITALIC = "Helvetica-Oblique"


def _try_register_devanagari() -> bool:
    """Register a local Devanagari font if present (Marathi/Hindi rendering support)."""
    candidates = [
        Path(__file__).resolve().parents[2] / "assets" / "fonts" / "NotoSansDevanagari-Regular.ttf",
        Path("C:/Windows/Fonts/Nirmala.ttf"),
        Path("C:/Windows/Fonts/mangal.ttf"),
    ]
    for path in candidates:
        if path.exists():
            try:
                if "Devanagari" not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(TTFont("Devanagari", str(path)))
                return True
            except (OSError, ValueError) as exc:
                logger.debug("Optional Devanagari font %s unavailable: %s", path, exc)
    return False


def _fmt_inr(value: Decimal | str | None) -> str:
    d = Decimal(str(value or "0.00")).quantize(Decimal("0.01"))
    return f"INR {d:,.2f}"


def render_salary_slip_pdf(record: PayrollRecord) -> bytes:
    """Generate a professional A4 PDF salary slip from the finalized payroll snapshot."""
    _try_register_devanagari()
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    slip_no = record.slip_no or (
        f"SLIP-{record.payroll_period.year}{record.payroll_period.month:02d}"
        f"-{record.employee.employee_code}"
    )
    pdf.setTitle(f"Salary Slip - {record.employee.employee_code} ({slip_no})")

    # Header bar
    pdf.setFillColor(colors.HexColor("#0F172A"))
    pdf.rect(0, height - 88, width, 88, stroke=0, fill=1)
    # Amber logo mark
    pdf.setFillColor(colors.HexColor("#D97706"))
    pdf.roundRect(40, height - 66, 36, 36, 5, stroke=0, fill=1)
    pdf.setFillColor(colors.white)
    pdf.setFont(_FONT_BOLD, 16)
    pdf.drawCentredString(58, height - 54, "SC")

    pdf.setFont(_FONT_BOLD, 15)
    pdf.drawString(88, height - 42, record.organization.name)
    pdf.setFont(_FONT_REGULAR, 9)
    pdf.setFillColor(colors.HexColor("#CBD5E1"))
    pdf.drawString(88, height - 57, f"Plant: {record.plant.code} - {record.plant.name}")
    pdf.drawString(88, height - 71, f"MONTHLY SALARY SLIP  |  Slip No: {slip_no}")

    pdf.setFillColor(colors.HexColor("#FDE68A"))
    pdf.setFont(_FONT_BOLD, 10)
    pdf.drawRightString(
        width - 40,
        height - 46,
        f"Period: {record.payroll_period.year}-{record.payroll_period.month:02d}",
    )
    pdf.setFont(_FONT_REGULAR, 9)
    pdf.setFillColor(colors.white)
    pdf.drawRightString(width - 40, height - 62, f"Status: {record.status.upper()}")

    # Employee & Period Metadata Box
    y = height - 110
    pdf.setStrokeColor(colors.HexColor("#CBD5E1"))
    pdf.setFillColor(colors.HexColor("#F8FAFC"))
    pdf.rect(40, y - 58, width - 80, 62, stroke=1, fill=1)
    pdf.setFillColor(colors.HexColor("#0F172A"))
    desig = (
        record.employee.designation_ref.name
        if record.employee.designation_ref_id
        else (record.employee.designation or "Staff")
    )
    pdf.setFont(_FONT_BOLD, 9)
    pdf.drawString(52, y - 16, "Employee Name:")
    pdf.drawString(52, y - 34, "Employee ID:")
    pdf.drawString(52, y - 50, "Designation:")
    pdf.setFont(_FONT_REGULAR, 9)
    pdf.drawString(145, y - 16, record.employee.full_name)
    pdf.drawString(145, y - 34, record.employee.employee_code)
    pdf.drawString(145, y - 50, desig)

    pdf.setFont(_FONT_BOLD, 9)
    pdf.drawString(320, y - 16, "Fixed Monthly Salary:")
    pdf.drawString(320, y - 34, "Actual Calendar Days:")
    pdf.drawString(320, y - 50, "Per-Day Rate:")
    pdf.setFont(_FONT_REGULAR, 9)
    pdf.drawRightString(width - 52, y - 16, _fmt_inr(record.rate_snapshot))
    pdf.drawRightString(width - 52, y - 34, str(record.policy_days_snapshot))
    pdf.drawRightString(width - 52, y - 50, _fmt_inr(record.per_day_rate_snapshot))

    # Attendance Breakdown (clearly separating actual present vs paid leave/holidays/weekly offs)
    y -= 82
    pdf.setFont(_FONT_BOLD, 10)
    pdf.setFillColor(colors.HexColor("#0F172A"))
    pdf.drawString(40, y, "Attendance Summary (Actual vs Payable Equivalents)")
    y -= 10
    pdf.setStrokeColor(colors.HexColor("#D97706"))
    pdf.line(40, y, width - 40, y)
    y -= 16

    att_grid = [
        (
            "Actual Present Days",
            str(record.present_days_snapshot),
            "Absent Days",
            str(record.absent_days_snapshot),
        ),
        (
            "Half Days",
            str(record.half_days_snapshot),
            "Paid Leave Days",
            str(record.paid_leave_days_snapshot),
        ),
        (
            "Unpaid Leave Days",
            str(record.unpaid_leave_days_snapshot),
            "Weekly Offs",
            str(record.weekly_off_days_snapshot),
        ),
        (
            "Holidays",
            str(record.holiday_days_snapshot),
            "Payable Day Equivalents",
            str(record.payable_units_snapshot),
        ),
    ]
    for l1, v1, l2, v2 in att_grid:
        pdf.setFont(_FONT_REGULAR, 8.5)
        pdf.drawString(44, y, l1)
        pdf.setFont(_FONT_BOLD, 8.5)
        pdf.drawRightString(270, y, v1)
        pdf.setFont(_FONT_REGULAR, 8.5)
        pdf.drawString(310, y, l2)
        pdf.setFont(_FONT_BOLD, 8.5)
        pdf.drawRightString(width - 44, y, v2)
        y -= 15

    if record.missing_attendance_days > 0:
        pdf.setFont(_FONT_ITALIC, 8)
        pdf.setFillColor(colors.HexColor("#B45309"))
        pdf.drawString(
            44,
            y,
            f"Note: {record.missing_attendance_days} unmarked date(s) were flagged for review "
            "(not auto-marked as absent).",
        )
        pdf.setFillColor(colors.HexColor("#0F172A"))
        y -= 14

    # Earnings & Deductions Breakdown
    y -= 10
    pdf.setFont(_FONT_BOLD, 10)
    pdf.drawString(40, y, "Salary Calculation & Deductions")
    y -= 10
    pdf.line(40, y, width - 40, y)
    y -= 16

    earned_display = (
        record.earned_salary if record.earned_salary > 0 else record.gross_earnings
    )
    calc_rows = [
        ("Fixed Monthly Salary", _fmt_inr(record.rate_snapshot)),
        ("Actual Calendar Days in Month", str(record.policy_days_snapshot)),
        ("Per-Day Calculation Rate (exact in math)", _fmt_inr(record.per_day_rate_snapshot)),
        ("Total Payable Day Equivalents", str(record.payable_units_snapshot)),
        (
            "Earned Salary (Monthly / Cal. Days x Payable Days)",
            _fmt_inr(earned_display),
        ),
        (
            "Add: Allowances + Bonuses + Overtime",
            _fmt_inr(record.allowances + record.bonuses + record.overtime_pay),
        ),
        ("Less: Other Approved Deductions", f"- {_fmt_inr(record.deductions_total)}"),
        ("Less: Recoverable Salary Advances", f"- {_fmt_inr(record.advance_recovery_total)}"),
    ]
    if record.unrecovered_advance_balance > 0:
        calc_rows.append(
            (
                "Carry-Forward Unrecovered Advance Balance",
                _fmt_inr(record.unrecovered_advance_balance),
            )
        )

    for label, val in calc_rows:
        is_bold = label in ("Earned Salary",)
        pdf.setFont(_FONT_BOLD if is_bold else _FONT_REGULAR, 9)
        pdf.drawString(44, y, label)
        pdf.drawRightString(width - 44, y, val)
        y -= 16

    # Net Payable Highlight Band
    y -= 4
    pdf.setFillColor(colors.HexColor("#FEF3C7"))
    pdf.setStrokeColor(colors.HexColor("#D97706"))
    pdf.rect(40, y - 20, width - 80, 26, stroke=1, fill=1)
    pdf.setFillColor(colors.HexColor("#78350F"))
    pdf.setFont(_FONT_BOLD, 10.5)
    pdf.drawString(52, y - 11, "FINAL SALARY PAYABLE")
    pdf.drawRightString(width - 52, y - 11, _fmt_inr(record.net_payable))
    y -= 36

    # Payment Summary
    pdf.setFillColor(colors.HexColor("#0F172A"))
    pdf.setFont(_FONT_BOLD, 9)
    pdf.drawString(44, y, f"Salary Paid: {_fmt_inr(record.paid_amount)}")
    pdf.drawString(240, y, f"Pending Salary: {_fmt_inr(record.pending_amount)}")
    pdf.drawRightString(width - 44, y, f"Payment Status: {record.status.replace('_', ' ').title()}")
    y -= 16

    allocs = list(
        record.payment_allocations.select_related("salary_payment").order_by(
            "salary_payment__payment_date"
        )
    )
    if allocs:
        pdf.setFont(_FONT_REGULAR, 8)
        for alloc in allocs[:5]:
            p = alloc.salary_payment
            pdf.drawString(
                48,
                y,
                f"Paid {p.payment_date}: {_fmt_inr(alloc.amount)} via "
                f"{p.payment_method.replace('_', ' ').title()} "
                f"({p.reference_no or 'No Ref'}) [{p.status}]",
            )
            y -= 12

    # Advance Recovery / History Table
    recoveries = list(
        record.advance_recoveries.select_related("advance").order_by("advance__advance_date")
    )
    if recoveries and y > 150:
        y -= 10
        pdf.setFont(_FONT_BOLD, 9.5)
        pdf.drawString(40, y, "Recovered Salary Advance History")
        y -= 8
        pdf.line(40, y, width - 40, y)
        y -= 13
        pdf.setFont(_FONT_REGULAR, 8)
        for rec_row in recoveries[:10]:
            adv = rec_row.advance
            pdf.drawString(
                44,
                y,
                f"{adv.advance_date}  |  {adv.advance_no}  |  "
                f"{adv.payment_method.replace('_', ' ').title()}  |  {adv.reason[:32]}",
            )
            pdf.drawRightString(width - 44, y, _fmt_inr(rec_row.amount))
            y -= 12

    # Signature lines anchored near bottom
    sig_y = max(72, min(y - 40, 120))
    pdf.setStrokeColor(colors.HexColor("#64748B"))
    pdf.line(50, sig_y, 210, sig_y)
    pdf.line(width - 210, sig_y, width - 50, sig_y)
    pdf.setFont(_FONT_REGULAR, 8.5)
    pdf.setFillColor(colors.HexColor("#334155"))
    pdf.drawCentredString(130, sig_y - 12, "Employee Signature")
    pdf.drawCentredString(width - 130, sig_y - 12, "Authorized Signatory")

    pdf.setFont(_FONT_ITALIC, 7.5)
    pdf.setFillColor(colors.HexColor("#64748B"))
    pdf.drawString(
        40,
        32,
        "System-generated record from StoneCrusher ERP. "
        "Recording a payment does not execute a real bank/UPI transfer.",
    )

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def render_advance_receipt_pdf(advance: EmployeeAdvance) -> bytes:
    """Generate a printable receipt PDF for a recorded salary advance payment."""
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    pdf.setTitle(f"Advance Receipt - {advance.advance_no}")
    pdf.setFillColor(colors.HexColor("#0F172A"))
    pdf.rect(0, height - 76, width, 76, stroke=0, fill=1)
    pdf.setFillColor(colors.white)
    pdf.setFont(_FONT_BOLD, 14)
    pdf.drawString(48, height - 38, advance.organization.name)
    pdf.setFont(_FONT_REGULAR, 9)
    pdf.setFillColor(colors.HexColor("#FDE68A"))
    pdf.drawString(48, height - 56, f"SALARY ADVANCE RECEIPT  |  {advance.advance_no}")

    y = height - 115
    rows = [
        ("Advance Transaction ID", advance.advance_no),
        ("Employee ID", advance.employee.employee_code),
        ("Employee Name", advance.employee.full_name),
        ("Plant", f"{advance.plant.code} — {advance.plant.name}"),
        ("Payment Date", str(advance.advance_date)),
        ("Advance Amount", _fmt_inr(advance.amount)),
        ("Payment Method", advance.payment_method.replace("_", " ").title()),
        ("Reference Number", advance.reference_no or "—"),
        ("Reason / Notes", advance.reason or "—"),
        ("Recovered So Far", _fmt_inr(advance.recovered_amount)),
        ("Outstanding Balance", _fmt_inr(advance.remaining_amount)),
        ("Status", advance.status.replace("_", " ").title()),
    ]
    for label, val in rows:
        is_bold = label in ("Advance Amount", "Outstanding Balance")
        pdf.setFont(_FONT_BOLD if is_bold else _FONT_REGULAR, 10)
        pdf.setFillColor(colors.HexColor("#0F172A"))
        pdf.drawString(50, y, label)
        pdf.drawRightString(width - 50, y, val)
        y -= 22

    pdf.line(50, y - 16, 210, y - 16)
    pdf.line(width - 210, y - 16, width - 50, y - 16)
    pdf.setFont(_FONT_REGULAR, 8.5)
    pdf.drawCentredString(130, y - 28, "Received By (Employee)")
    pdf.drawCentredString(width - 130, y - 28, "Authorized Signatory")

    pdf.setFont(_FONT_ITALIC, 7.5)
    pdf.setFillColor(colors.HexColor("#64748B"))
    pdf.drawString(
        50,
        36,
        "Recorded in StoneCrusher ERP. Not an automated bank/UPI transfer confirmation.",
    )
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
