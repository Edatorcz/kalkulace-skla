"""Export zakázkového listu do PDF (A6 na šířku), náhrada za QuestPDF."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A6, landscape
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Spacer, Paragraph
from reportlab.lib.styles import ParagraphStyle

from .config import Settings, resource_dir
from .colors import ITEM_COLORS
from .domain import Order, money, num

INK = colors.HexColor("#1D2B2A")
EDGE = colors.HexColor("#2E7D72")
HEAD_BG = colors.HexColor("#DCEBE7")
RULE = colors.HexColor("#9DB8B2")

_fonts_ready = False


def _register_fonts() -> None:
    global _fonts_ready
    if _fonts_ready:
        return
    fdir = resource_dir() / "assets" / "fonts"
    pdfmetrics.registerFont(TTFont("Sklova", str(fdir / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("Sklova-Bold", str(fdir / "DejaVuSans-Bold.ttf")))
    _fonts_ready = True


# -- číslování zakázek (stejná logika jako v originále) -----------------------
def _target_dir(settings: Settings) -> Path:
    d = settings.order_list_save_folder
    if settings.generate_year_folder:
        d = d / str(datetime.now().year)
    d.mkdir(parents=True, exist_ok=True)
    return d


def next_order_number(settings: Settings) -> str:
    d = _target_dir(settings)
    if settings.generate_number_from_last:
        nums = [int(p.stem) for p in d.glob("*.pdf") if p.stem.isdigit()]
        return str(max(nums) + 1) if nums else "1"
    return datetime.now().strftime("%Y%m%d%H%M%S")


def _order_rows(order: Order) -> list[tuple[list[str], str | None, bool]]:
    """Řádky prostřední tabulky – materiál a pod ním úkony (jako v originále).

    Vrací (buňky, barva položky, začíná nový kus skla).
    """
    rows = []
    for lst in order.lists:
        count = f"{lst.order_count} ks"
        for item in lst.items:
            m = item.glass_material
            first = [m.material, f"{num(m.thickness)} mm", count,
                     item.side_label if item.has_sides else "—",
                     num(item.size, 4) + (f"<br/>Σ {num(item.size * lst.order_count, 4)}" if lst.order_count > 1 else "")]
            ops = item.glass_operations
            if not ops:
                rows.append((first + ["", ""], lst.color, True))
                continue
            for i, op in enumerate(ops):
                qty = f"{num(op.size, 1 if op.unit.strip().lower() == 'mm' else 3)} {op.unit}"
                rows.append(((first if i == 0 else [""] * 5) + [op.operation.operation, qty], lst.color, i == 0))
    return rows


PORTRAIT, LANDSCAPE = "portrait", "landscape"


def build_pdf(order: Order, settings: Settings, path: Path, number: str, orientation: str = PORTRAIT) -> Path:
    """Zakázkový list ve formátu A6 – na výšku nebo na šířku."""
    _register_fonts()
    portrait = orientation == PORTRAIT
    page = A6 if portrait else landscape(A6)
    margin = 4 * mm if portrait else 5 * mm
    doc = SimpleDocTemplate(str(path), pagesize=page, leftMargin=margin, rightMargin=margin,
                            topMargin=margin, bottomMargin=margin,
                            title=f"Zakázkový list {number}", author=settings.location)
    width = page[0] - 2 * margin
    fs = 5.2 if portrait else 5.5
    cell = ParagraphStyle("c", fontName="Sklova", fontSize=fs, leading=fs * 1.2, textColor=INK)
    head = ParagraphStyle("h", parent=cell, fontName="Sklova-Bold", textColor=INK)

    def P(t, st=cell):
        return Paragraph(str(t), st)

    story = []
    # Hlavička: provozovna | číslo zakázky + datum
    loc = ParagraphStyle("loc", fontName="Sklova-Bold", fontSize=8 if portrait else 9,
                         leading=10 if portrait else 11, textColor=INK)
    split = 0.6 if portrait else 2 / 3
    hdr = Table([[Paragraph(settings.location, loc), P(f"Číslo zak.: <b>{number}</b>")],
                 ["", P(f"Datum: {datetime.now():%d.%m.%Y}")]],
                colWidths=[width * split, width * (1 - split)])
    hdr.setStyle(TableStyle([
        ("SPAN", (0, 0), (0, 1)), ("VALIGN", (0, 0), (0, 1), "MIDDLE"),
        ("BOX", (0, 0), (-1, -1), 0.8, EDGE), ("LINEBEFORE", (1, 0), (1, 1), 0.5, RULE),
        ("LINEBELOW", (1, 0), (1, 0), 0.5, RULE), ("BACKGROUND", (1, 0), (1, 0), HEAD_BG),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
    ]))
    story += [hdr, Spacer(1, 3 * mm)]

    cols = ["Materiál", "Síla", "Počet ks", "Rozměr (cm)", "Obsah (m²)", "Úkon", "Množství"]
    rel = [2.4, 1, 1, 1.5, 1.1, 2.6, 1.3] if portrait else [3, 1, 1, 1.3, 1, 3, 1.2]
    cw = [width * r / sum(rel) for r in rel]
    rows = _order_rows(order)
    data = [[P(c, head) for c in cols]] + [[P(v) for v in r] for r, _, _ in rows]
    t = Table(data, colWidths=cw, repeatRows=1)
    pad = 1.2 if portrait else 1.5
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, EDGE),
        ("BOX", (0, 0), (-1, -1), 0.5, RULE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), pad), ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
        ("LEFTPADDING", (0, 0), (-1, -1), 2.5), ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
    ]
    for i, (_, color, starts) in enumerate(rows, start=1):
        if starts and i > 1:   # oddělovač mezi kusy skla
            style.append(("LINEABOVE", (0, i), (-1, i), 0.4, RULE))
        if color in ITEM_COLORS:  # podbarvení položky
            style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor(ITEM_COLORS[color][2])))
            style.append(("LINEBEFORE", (0, i), (0, i), 2.2, colors.HexColor(ITEM_COLORS[color][1])))
    t.setStyle(TableStyle(style))
    story += [t, Spacer(1, 3 * mm)]

    # Souhrn
    small = ParagraphStyle("s", parent=cell, fontSize=fs * 0.85, textColor=RULE)
    exact = ""
    if abs(order.total_exact - order.total) > 0.004:
        exact = f"<br/><font size={fs * 0.85:.1f} color='#6B8580'>přesně {money(order.total_exact)}</font>"
    sums = [("Cena bez DPH", money(order.total) + exact), ("Sazba DPH", f"{num(order.dph_value)} %"),
            ("DPH", money(order.dph)), ("Cena celkem", money(order.total_with_dph))]
    if portrait:
        # na výšku: ceny v jednom řádku, podpis zvlášť přes celou šířku
        srel = [2.2, 1.2, 2, 2.2]
        sw = [width * r / sum(srel) for r in srel]
        st = Table([[P(c, head) for c, _ in sums], [P(v) for _, v in sums],
                    [P("Podpis zákazníka", head), "", "", ""], ["", "", "", ""]],
                   colWidths=sw, rowHeights=[None, None, None, 10 * mm])
        st.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG), ("BACKGROUND", (0, 2), (-1, 2), HEAD_BG),
            ("SPAN", (0, 2), (-1, 2)), ("SPAN", (0, 3), (-1, 3)),
            ("BOX", (0, 0), (-1, -1), 0.8, EDGE), ("INNERGRID", (0, 0), (-1, 1), 0.4, RULE),
            ("LINEABOVE", (0, 2), (-1, 3), 0.4, RULE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
        ]))
    else:
        sum_cols = [c for c, _ in sums] + ["Podpis zákazníka"]
        sum_vals = [v for _, v in sums] + [""]
        srel = [2, 1, 2, 2, 3]
        sw = [width * r / sum(srel) for r in srel]
        st = Table([[P(c, head) for c in sum_cols], [P(v) for v in sum_vals]], colWidths=sw,
                   rowHeights=[None, 9 * mm])
        st.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG), ("BOX", (0, 0), (-1, -1), 0.8, EDGE),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, RULE), ("VALIGN", (0, 1), (-1, 1), "MIDDLE"),
        ]))
    story.append(st)
    doc.build(story)
    return path


def export_order(order: Order, settings: Settings, orientation: str = PORTRAIT,
                 path: Path | None = None) -> Path:
    """Vygeneruje PDF do složky zakázkových listů a případně ho otevře.

    Když je zadaná `path` (úprava dřív vystaveného listu), list se přepíše a ponechá si číslo.
    """
    if path is None:
        number = next_order_number(settings)
        path = _target_dir(settings) / f"{number}.pdf"
    else:
        number = path.stem
    build_pdf(order, settings, path, number, orientation)
    from .history import record_export
    record_export(order, path, orientation)
    if settings.open_after_generate:
        open_file(path)
    return path


def open_file(path: Path) -> None:
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except OSError:
        pass
