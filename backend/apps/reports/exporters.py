"""Formula-safe Excel (OpenPyXL) and PDF (ReportLab) report exporters (AC-15)."""
import io
from typing import Any

from openpyxl import Workbook
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas

MAX_EXPORT_ROWS = 5000
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_excel_cell(value: Any) -> Any:
    """Neutralize spreadsheet formula injection payloads (AC-15).

    Numbers and booleans pass through cleanly so numeric sums still work.
    Any string beginning with `=`, `+`, `-`, `@`, `\\t`, or `\\r` is prefixed
    with a leading apostrophe so spreadsheet software treats it as literal text.
    """
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return f"'{value}"
    return value


def build_xlsx_report(*, title: str, headers: list[str], rows: list[list[Any]]) -> bytes:
    """Render an Excel workbook with formula-injection protection and row cap."""
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]

    ws.append([sanitize_excel_cell(h) for h in headers])
    for row in rows[:MAX_EXPORT_ROWS]:
        ws.append([sanitize_excel_cell(cell) for cell in row])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_pdf_report(*, title: str, headers: list[str], rows: list[list[Any]]) -> bytes:
    """Render a compact landscape tabular PDF report via ReportLab."""
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=landscape(A4))
    width, height = landscape(A4)

    pdf.setTitle(title)
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(36, height - 42, f"StoneCrusher ERP — {title}")

    col_count = max(1, len(headers))
    usable_width = width - 72
    col_w = usable_width / col_count

    y = height - 70
    pdf.setFont("Helvetica-Bold", 8)
    for i, h in enumerate(headers):
        pdf.drawString(36 + i * col_w, y, str(h)[:22])
    y -= 14
    pdf.line(36, y + 6, width - 36, y + 6)

    pdf.setFont("Helvetica", 7.5)
    for row in rows[:MAX_EXPORT_ROWS]:
        if y < 40:
            pdf.showPage()
            y = height - 42
            pdf.setFont("Helvetica", 7.5)
        for i, cell in enumerate(row):
            pdf.drawString(36 + i * col_w, y, str(cell if cell is not None else "")[:24])
        y -= 12

    pdf.showPage()
    pdf.save()
    return buf.getvalue()
