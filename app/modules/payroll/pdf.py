from datetime import datetime
from decimal import Decimal


def _pdf_str(value: str) -> str:
    ascii_safe = value.encode("ascii", errors="replace").decode("ascii")
    return ascii_safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def render_payslip_pdf(
    *,
    employee_name: str,
    employee_code: str,
    month_label: str,
    gross_amount: Decimal,
    deductions_amount: Decimal,
    net_amount: Decimal,
    status: str,
    published_at: datetime | None,
) -> bytes:
    """Render an official printable PDF 1.4 payslip statement without external dependencies."""
    pub_text = published_at.strftime("%d %b %Y") if published_at else "-"
    lines = [
        # Dark Espresso Header Banner
        "0.129 0.094 0.071 rg",
        "36 720 523 64 re f",
        # Terracotta Accent Strip
        "0.851 0.333 0.196 rg",
        "36 716 523 4 re f",
        # Brand Heading
        "BT /F2 17 Tf 0.965 0.945 0.906 rg 54 756 Td (YUVEXA WORKSPACE) Tj ET",
        "BT /F1 10 Tf 0.780 0.730 0.680 rg 54 736 Td (Official Monthly Payslip Statement) Tj ET",
        f"BT /F2 11 Tf 0.965 0.945 0.906 rg 410 756 Td ({_pdf_str(month_label)}) Tj ET",
        f"BT /F1 9 Tf 0.780 0.730 0.680 rg 410 736 Td (Status: {_pdf_str(status)}) Tj ET",
        # Employee Summary Card
        "0.980 0.969 0.949 rg 36 616 523 84 re f",
        "0.906 0.871 0.824 RG 0.8 w 36 616 523 84 re S",
        "BT /F2 10 Tf 0.506 0.467 0.435 rg 54 678 Td (EMPLOYEE DETAILS) Tj ET",
        f"BT /F2 13 Tf 0.129 0.094 0.071 rg 54 656 Td ({_pdf_str(employee_name)}) Tj ET",
        (
            f"BT /F1 10 Tf 0.227 0.169 0.133 rg 54 636 Td "
            f"(Employee Code: {_pdf_str(employee_code)}    |    "
            f"Published: {_pdf_str(pub_text)}) Tj ET"
        ),
        # Pay Breakdown Table
        "0.980 0.969 0.949 rg 36 456 523 140 re f",
        "0.906 0.871 0.824 RG 0.8 w 36 456 523 140 re S",
        "BT /F2 10 Tf 0.506 0.467 0.435 rg 54 574 Td (COMPENSATION BREAKDOWN) Tj ET",
        "36 560 m 559 560 l S",
        "BT /F1 11 Tf 0.129 0.094 0.071 rg 54 536 Td (Gross Earnings) Tj ET",
        (
            f"BT /F2 11 Tf 0.118 0.510 0.298 rg 410 536 Td "
            f"(INR {gross_amount:,.2f}) Tj ET"
        ),
        "BT /F1 11 Tf 0.129 0.094 0.071 rg 54 510 Td (Total Deductions) Tj ET",
        (
            f"BT /F2 11 Tf 0.851 0.333 0.196 rg 410 510 Td "
            f"(- INR {deductions_amount:,.2f}) Tj ET"
        ),
        "36 492 m 559 492 l S",
        "BT /F2 13 Tf 0.129 0.094 0.071 rg 54 469 Td (Net Pay Disbursed) Tj ET",
        f"BT /F2 13 Tf 0.129 0.094 0.071 rg 410 469 Td (INR {net_amount:,.2f}) Tj ET",
        # Footer
        (
            "BT /F1 8.5 Tf 0.506 0.467 0.435 rg 36 416 Td "
            "(System-generated statement from YUVEXA CRM - Domain: yuvexa.co.in) Tj ET"
        ),
    ]
    stream_bytes = "\n".join(lines).encode("ascii", errors="replace")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> "
            b"/Contents 6 0 R >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n",
        (
            f"6 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream\nendobj\n"
        ),
    ]

    buf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(len(buf))
        buf.extend(obj)

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        (
            f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(buf)
