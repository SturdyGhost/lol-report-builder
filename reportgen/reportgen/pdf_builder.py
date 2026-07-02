from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence, Tuple, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

@dataclass
class Theme:
    page_size = letter
    margin = 0.65 * inch
    accent = colors.HexColor("#3B82F6")
    accent2 = colors.HexColor("#F59E0B")
    gray = colors.HexColor("#475569")
    light = colors.HexColor("#F1F5F9")
    danger = colors.HexColor("#EF4444")
    ok = colors.HexColor("#10B981")

def build_styles() -> dict:
    styles = getSampleStyleSheet()

    styles.add(ParagraphStyle(
        name="H1",
        parent=styles["Heading1"],
        fontSize=20,
        leading=24,
        spaceAfter=10,
        textColor=Theme.accent,
    ))
    styles.add(ParagraphStyle(
        name="H2",
        parent=styles["Heading2"],
        fontSize=14,
        leading=18,
        spaceBefore=6,
        spaceAfter=6,
        textColor=Theme.gray,
    ))
    styles.add(ParagraphStyle(
        name="Body",
        parent=styles["BodyText"],
        fontSize=9.8,
        leading=13,
        spaceAfter=6,
    ))
    styles.add(ParagraphStyle(
        name="Small",
        parent=styles["BodyText"],
        fontSize=8.6,
        leading=11.3,
        textColor=Theme.gray,
        spaceAfter=4,
    ))
    styles.add(ParagraphStyle(
        name="KPI",
        parent=styles["BodyText"],
        fontSize=10.2,
        leading=13,
        spaceAfter=4,
        textColor=colors.black,
    ))
    return styles

def doc(out_path: str) -> SimpleDocTemplate:
    return SimpleDocTemplate(
        out_path,
        pagesize=Theme.page_size,
        leftMargin=Theme.margin,
        rightMargin=Theme.margin,
        topMargin=Theme.margin,
        bottomMargin=Theme.margin,
        title="LoL Player Report",
        author="Lol Stats",
    )

def styled_table(data: Sequence[Sequence], col_widths: Optional[List[float]] = None, header_rows: int = 1) -> Table:
    t = Table(data, colWidths=col_widths, hAlign="LEFT")
    ts = TableStyle([
        ("BACKGROUND", (0,0), (-1,0), Theme.light),
        ("TEXTCOLOR", (0,0), (-1,0), Theme.gray),
        ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
        ("FONTSIZE", (0,0), (-1,0), 9),
        ("ALIGN", (0,0), (-1,0), "LEFT"),
        ("LINEBELOW", (0,0), (-1,0), 0.5, colors.HexColor("#CBD5E1")),
        ("FONTSIZE", (0,1), (-1,-1), 9),
        ("VALIGN", (0,0), (-1,-1), "TOP"),
        ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.white, colors.HexColor("#FAFAFA")]),
        ("GRID", (0,0), (-1,-1), 0.25, colors.HexColor("#E2E8F0")),
        ("LEFTPADDING", (0,0), (-1,-1), 6),
        ("RIGHTPADDING", (0,0), (-1,-1), 6),
        ("TOPPADDING", (0,0), (-1,-1), 4),
        ("BOTTOMPADDING", (0,0), (-1,-1), 4),
    ])
    t.setStyle(ts)
    return t

def add_image(path: str, width: float = 6.6*inch) -> Image:
    img = Image(path)
    img.drawWidth = width
    # preserve aspect ratio
    img.drawHeight = img.imageHeight * (width / img.imageWidth)
    return img
