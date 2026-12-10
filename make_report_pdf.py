#!/usr/bin/env python3
"""Convert VERICLAIM_REPORT.md to a PDF using reportlab (no external deps)."""
import re
import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER
from reportlab.platypus import (
    BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer,
    Table, TableStyle, HRFlowable, KeepTogether,
)

SRC = Path("VERICLAIM_REPORT.md")
OUT = Path("VERICLAIM_REPORT.pdf")

# ---------------------------------------------------------------- styles
styles = {}
styles["title"] = ParagraphStyle(
    "title", fontName="Helvetica-Bold", fontSize=17, leading=21,
    alignment=TA_CENTER, spaceAfter=6, textColor=colors.HexColor("#1a1a1a"),
)
styles["subtitle"] = ParagraphStyle(
    "subtitle", fontName="Helvetica", fontSize=10, leading=13,
    alignment=TA_CENTER, spaceAfter=2, textColor=colors.HexColor("#555555"),
)
styles["h1"] = ParagraphStyle(
    "h1", fontName="Helvetica-Bold", fontSize=13, leading=16,
    spaceBefore=14, spaceAfter=6, textColor=colors.HexColor("#1a1a1a"),
)
styles["h2"] = ParagraphStyle(
    "h2", fontName="Helvetica-Bold", fontSize=11, leading=14,
    spaceBefore=10, spaceAfter=4, textColor=colors.HexColor("#2a2a2a"),
)
styles["body"] = ParagraphStyle(
    "body", fontName="Helvetica", fontSize=9.5, leading=13,
    alignment=TA_LEFT, spaceAfter=5,
)
styles["bullet"] = ParagraphStyle(
    "bullet", parent=styles["body"], leftIndent=14, bulletIndent=4, spaceAfter=2,
)
styles["cell"] = ParagraphStyle(
    "cell", fontName="Helvetica", fontSize=8.5, leading=11,
)
styles["cellb"] = ParagraphStyle(
    "cellb", fontName="Helvetica-Bold", fontSize=8.5, leading=11,
)
styles["caption"] = ParagraphStyle(
    "caption", fontName="Helvetica-Oblique", fontSize=8, leading=10,
    alignment=TA_CENTER, textColor=colors.HexColor("#666666"), spaceAfter=8,
)
styles["meta"] = ParagraphStyle(
    "meta", fontName="Helvetica", fontSize=9, leading=12,
    alignment=TA_LEFT, spaceAfter=1,
)


def md_to_paras(text):
    """Very small markdown subset -> list of flowables."""
    flowables = []
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        raw = lines[i]
        line = raw.rstrip()

        # blank line
        if not line.strip():
            flowables.append(Spacer(1, 4))
            i += 1
            continue

        # horizontal rule
        if re.match(r"^[-*_]{3,}\s*$", line):
            flowables.append(HRFlowable(width="100%", thickness=0.7,
                                        color=colors.HexColor("#cccccc"),
                                        spaceBefore=6, spaceAfter=6))
            i += 1
            continue

        # header
        m = re.match(r"^(#{1,3})\s+(.+)$", line)
        if m:
            level = len(m.group(1))
            text_ = inline(m.group(2).strip())
            if level == 1:
                flowables.append(Paragraph(text_, styles["h1"]))
            elif level == 2:
                flowables.append(Paragraph(text_, styles["h2"]))
            else:
                flowables.append(Paragraph(text_, styles["h2"]))
            i += 1
            continue

        # table
        if line.strip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                rows.append(cells)
                i += 1
            flowables.append(make_table(rows))
            continue

        # bullet list
        m = re.match(r"^[-*]\s+(.+)$", line)
        if m:
            items = []
            while i < len(lines) and re.match(r"^[-*]\s+", lines[i]):
                items.append(inline(re.sub(r"^[-*]\s+", "", lines[i]).strip()))
                i += 1
            for item in items:
                flowables.append(Paragraph(f"•&nbsp;&nbsp;{item}", styles["bullet"]))
            continue

        # paragraph (possibly multi-line until blank)
        paras = [inline(line)]
        i += 1
        while i < len(lines) and lines[i].strip() and not lines[i].strip().startswith(("#", "|", "-", "*", "---")):
            paras.append(inline(lines[i].strip()))
            i += 1
        flowables.append(Paragraph(" ".join(paras), styles["body"]))

    return flowables


def inline(text):
    """Apply bold **text**."""
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)


def make_table(rows):
    if not rows:
        return Spacer(1, 4)
    data = []
    for r, row in enumerate(rows):
        data.append([Paragraph(c, styles["cellb"] if r == 0 else styles["cell"]) for c in row])
    t = Table(data, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8e8")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#999999")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def header_footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(colors.HexColor("#777777"))
    canvas.drawString(15 * mm, 10 * mm, "VeriClaim — HackShield Graduate Hackathon 2026")
    canvas.drawRightString(
        A4[0] - 15 * mm, 10 * mm, f"Page {doc.page}"
    )
    canvas.restoreState()


def main():
    text = SRC.read_text(encoding="utf-8")
    flowables = md_to_paras(text)

    doc = BaseDocTemplate(
        str(OUT), pagesize=A4,
        leftMargin=15 * mm, rightMargin=15 * mm,
        topMargin=15 * mm, bottomMargin=15 * mm,
        title="VeriClaim — HackShield Graduate Hackathon 2026",
        author="saad-zine",
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="main")
    doc.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=header_footer)])
    doc.build(flowables)
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
