"""Executive Carbon-styled PDF and Markdown report builders with vector analytics charts."""

from __future__ import annotations

import datetime as dt
import html
import math
import re
from typing import Any

from fpdf import FPDF
from fpdf.enums import TableBordersLayout
from fpdf.fonts import FontFace

from src.analytics import CandidateAnalytics, build_candidate_analytics

# IBM Carbon + CADENCE AI RGB palette
CARBON_NAVY = (14, 23, 38)
CARBON_BLUE = (15, 98, 254)
CARBON_BLUE_LIGHT = (237, 245, 255)
CARBON_BLUE_SOFT = (214, 232, 255)
CARBON_TEAL = (0, 125, 121)
CARBON_TEAL_LIGHT = (224, 248, 247)
CARBON_DARK = (22, 22, 22)
CARBON_BODY = (57, 57, 57)
CARBON_MUTED = (111, 111, 111)
CARBON_BG_LIGHT = (246, 248, 251)
CARBON_ROW_ALT = (248, 250, 253)
CARBON_BORDER = (218, 225, 234)
CARBON_TRACK = (229, 233, 240)
CARBON_AMBER = (178, 134, 0)
CARBON_WARN_BG = (255, 241, 241)
CARBON_WARN_FG = (218, 30, 40)


def _latin1_safe(text: str) -> str:
    """Convert Unicode punctuation to latin-1 safe equivalents for standard PDF fonts."""
    replacements = {
        "\u2014": "-",
        "\u2013": "-",
        "\u2019": "'",
        "\u2018": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "-",
        "\u2026": "...",
        "\u00b7": "|",
        "\u2192": "->",
        "\u2190": "<-",
        "\u2713": "[OK]",
        "\u2717": "[X]",
        "\u25cf": "-",
        "\u00a0": " ",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    text = re.sub(r"[^\x00-\xFF]", "", text)
    return text.encode("latin-1", errors="ignore").decode("latin-1")


def _clean_html_and_inline_md(text: str, preserve_newlines: bool = False) -> str:
    """Decode HTML entities, normalize <br> tags, and strip inline Markdown markers."""
    cleaned = html.unescape(text or "")
    if preserve_newlines:
        cleaned = re.sub(r"<br\s*/?>", "\n", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"</?(?:p|div|li|ul|ol|strong|em|b|i|code)>", "", cleaned, flags=re.IGNORECASE)
        lines = [ln.strip() for ln in cleaned.splitlines()]
        normalized_lines: list[str] = []
        for ln in lines:
            if re.match(r"^[\*\-]\s+", ln):
                ln = "- " + ln[2:].strip()
            elif re.match(r"^\*([^\s*].*)", ln):
                ln = "- " + ln[1:].strip()
            if ln:
                normalized_lines.append(ln)
        cleaned = "\n".join(normalized_lines)
    else:
        cleaned = re.sub(r"<br\s*/?>", "; ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"<[^>]+>", "", cleaned)

    cleaned = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", cleaned)
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"__(.+?)__", r"\1", cleaned)
    cleaned = re.sub(r"(?<!\w)\*([^\*\n]+?)\*(?!\w)", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]+?)`", r"\1", cleaned)
    return cleaned.strip()


def _break_long_tokens(pdf: FPDF, text: str, max_w: float) -> str:
    """Split any single unbreakable word exceeding max_w so multi_cell never overflows."""
    out_lines: list[str] = []
    for raw_line in text.splitlines() or [""]:
        tokens = raw_line.split(" ")
        fixed_tokens: list[str] = []
        for tok in tokens:
            if not tok or pdf.get_string_width(tok) <= max_w:
                fixed_tokens.append(tok)
                continue
            chunk = ""
            for ch in tok:
                if chunk and pdf.get_string_width(chunk + ch) > max_w:
                    fixed_tokens.append(chunk)
                    chunk = ch
                else:
                    chunk += ch
            if chunk:
                fixed_tokens.append(chunk)
        out_lines.append(" ".join(fixed_tokens))
    return "\n".join(out_lines)


def _write_wrapped(
    pdf: FPDF,
    text: str,
    line_h: float = 5.2,
    indent: float = 0.0,
) -> None:
    """Write wrapped text safely within printable page width, breaking overly long tokens."""
    safe = _latin1_safe(text).strip()
    if not safe:
        return
    avail = max(pdf.epw - indent, 22.0)
    bounded = _break_long_tokens(pdf, safe, avail - 1.5)
    pdf.set_x(pdf.l_margin + indent)
    pdf.multi_cell(
        avail,
        line_h,
        bounded,
        border=0,
        new_x="LMARGIN",
        new_y="NEXT",
    )


def _ensure_space(pdf: FPDF, needed_h: float) -> None:
    """Start a fresh page cleanly if less than needed_h remains."""
    if pdf.get_y() + needed_h > pdf.h - 18:
        pdf.add_page()


def _section_banner(
    pdf: FPDF,
    title: str,
    subtitle: str = "",
    fill_rgb: tuple[int, int, int] = CARBON_NAVY,
    accent_rgb: tuple[int, int, int] = CARBON_BLUE,
) -> None:
    """Render an executive section header strip with left accent bar."""
    _ensure_space(pdf, 24)
    x = pdf.l_margin
    y = pdf.get_y()
    h = 8.2 if not subtitle else 11.2

    pdf.set_fill_color(*fill_rgb)
    pdf.rect(x, y, pdf.epw, h, style="F", round_corners=True, corner_radius=1.4)
    pdf.set_fill_color(*accent_rgb)
    pdf.rect(x, y, 2.4, h, style="F")

    pdf.set_xy(x + 5.2, y + 1.6)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(pdf.epw - 8, 4.8, _latin1_safe(title), border=0)

    if subtitle:
        pdf.set_xy(x + 5.2, y + 6.2)
        pdf.set_text_color(198, 210, 226)
        pdf.set_font("Helvetica", "", 7.5)
        pdf.cell(pdf.epw - 8, 3.8, _latin1_safe(subtitle), border=0)

    pdf.set_xy(x, y + h + 3.0)


def _draw_donut_gauge(
    pdf: FPDF,
    x: float,
    y: float,
    w: float,
    h: float,
    score: float,
    tier_label: str,
    accent_rgb: tuple[int, int, int],
    subtitle: str,
) -> None:
    """Draw a vector radial donut gauge card rating the candidate out of 10."""
    # Panel frame
    pdf.set_fill_color(255, 255, 255)
    pdf.set_draw_color(*CARBON_BORDER)
    pdf.set_line_width(0.25)
    pdf.rect(x, y, w, h, style="DF", round_corners=True, corner_radius=2.0)

    pdf.set_xy(x + 4, y + 3.5)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_text_color(*CARBON_DARK)
    pdf.cell(w - 8, 4.5, _latin1_safe(subtitle), border=0)

    cx = x + w / 2.0
    cy = y + 34.0
    r_out = 20.5
    r_in = 14.2

    # Full background track ring using polygon ring segments
    steps = 72
    outer_pts: list[tuple[float, float]] = []
    inner_pts: list[tuple[float, float]] = []
    for i in range(steps + 1):
        ang = -math.pi / 2 + (2 * math.pi * i / steps)
        outer_pts.append((cx + r_out * math.cos(ang), cy + r_out * math.sin(ang)))
        inner_pts.append((cx + r_in * math.cos(ang), cy + r_in * math.sin(ang)))
    pdf.set_fill_color(*CARBON_TRACK)
    pdf.polygon(outer_pts + list(reversed(inner_pts)), style="F")

    # Active score arc (from 12 o'clock clockwise)
    pct = max(0.02, min(1.0, score / 10.0))
    arc_steps = max(4, int(round(steps * pct)))
    act_outer: list[tuple[float, float]] = []
    act_inner: list[tuple[float, float]] = []
    for i in range(arc_steps + 1):
        ang = -math.pi / 2 + (2 * math.pi * pct * i / arc_steps)
        act_outer.append((cx + r_out * math.cos(ang), cy + r_out * math.sin(ang)))
        act_inner.append((cx + r_in * math.cos(ang), cy + r_in * math.sin(ang)))
    pdf.set_fill_color(*accent_rgb)
    pdf.polygon(act_outer + list(reversed(act_inner)), style="F")

    # Center numeric score
    pdf.set_xy(cx - 14, cy - 6.0)
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(*CARBON_DARK)
    pdf.cell(28, 7.5, f"{score:.1f}", align="C")

    pdf.set_xy(cx - 14, cy + 1.5)
    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_text_color(*CARBON_MUTED)
    pdf.cell(28, 4.5, "OUT OF 10", align="C")

    # Tier badge pill at bottom
    pill_w = min(w - 14, 46.0)
    pill_x = cx - pill_w / 2.0
    pill_y = y + h - 10.5
    pdf.set_fill_color(*accent_rgb)
    pdf.rect(pill_x, pill_y, pill_w, 6.4, style="F", round_corners=True, corner_radius=1.5)
    pdf.set_xy(pill_x, pill_y + 1.1)
    pdf.set_font("Helvetica", "B", 7.8)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(pill_w, 4.2, _latin1_safe(tier_label.upper()), align="C")


def _draw_radar_chart(
    pdf: FPDF,
    x: float,
    y: float,
    w: float,
    h: float,
    analytics: CandidateAnalytics,
) -> None:
    """Draw a 5-axis vector competency radar (spider) chart with benchmark overlay."""
    pdf.set_fill_color(255, 255, 255)
    pdf.set_draw_color(*CARBON_BORDER)
    pdf.set_line_width(0.25)
    pdf.rect(x, y, w, h, style="DF", round_corners=True, corner_radius=2.0)

    pdf.set_xy(x + 4, y + 3.5)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_text_color(*CARBON_DARK)
    pdf.cell(w - 8, 4.5, "Competency Radar vs. Role Bar", border=0)

    metrics = analytics.competencies[:5]
    n = len(metrics)
    if n < 3:
        return

    cx = x + w / 2.0
    cy = y + 37.0
    max_r = 18.5

    # Concentric grid pentagons (2, 4, 6, 8, 10)
    pdf.set_line_width(0.18)
    for level in (2, 4, 6, 8, 10):
        r = max_r * (level / 10.0)
        pts = [
            (
                cx + r * math.cos(-math.pi / 2 + 2 * math.pi * idx / n),
                cy + r * math.sin(-math.pi / 2 + 2 * math.pi * idx / n),
            )
            for idx in range(n)
        ]
        pdf.set_draw_color(222, 228, 236)
        pdf.polygon(pts, style="D")

    # Radial spokes
    for idx in range(n):
        ang = -math.pi / 2 + 2 * math.pi * idx / n
        px = cx + max_r * math.cos(ang)
        py = cy + max_r * math.sin(ang)
        pdf.set_draw_color(210, 218, 228)
        pdf.line(cx, cy, px, py)

    # Target benchmark polygon
    bench_pts = [
        (
            cx + (max_r * m.benchmark / 10.0) * math.cos(-math.pi / 2 + 2 * math.pi * idx / n),
            cy + (max_r * m.benchmark / 10.0) * math.sin(-math.pi / 2 + 2 * math.pi * idx / n),
        )
        for idx, m in enumerate(metrics)
    ]
    pdf.set_draw_color(148, 163, 184)
    pdf.set_line_width(0.35)
    pdf.polygon(bench_pts, style="D")

    # Candidate score polygon (soft blue fill + strong blue stroke)
    cand_pts = [
        (
            cx + (max_r * m.score / 10.0) * math.cos(-math.pi / 2 + 2 * math.pi * idx / n),
            cy + (max_r * m.score / 10.0) * math.sin(-math.pi / 2 + 2 * math.pi * idx / n),
        )
        for idx, m in enumerate(metrics)
    ]
    pdf.set_fill_color(214, 232, 255)
    pdf.set_draw_color(*CARBON_BLUE)
    pdf.set_line_width(0.65)
    pdf.polygon(cand_pts, style="DF")

    # Vertex dots and labels
    for idx, (px, py) in enumerate(cand_pts):
        pdf.set_fill_color(*CARBON_BLUE)
        pdf.circle(px, py, 0.9, style="F")

        ang = -math.pi / 2 + 2 * math.pi * idx / n
        lbl_r = max_r + 5.0
        lx = cx + lbl_r * math.cos(ang)
        ly = cy + lbl_r * math.sin(ang)

        short_lbl = metrics[idx].label
        if len(short_lbl) > 15:
            short_lbl = short_lbl[:14] + "."
        txt = _latin1_safe(f"{short_lbl} ({metrics[idx].score:.1f})")

        pdf.set_font("Helvetica", "B", 6.3)
        pdf.set_text_color(*CARBON_DARK)
        tw = min(28.0, max(18.0, pdf.get_string_width(txt) + 2.0))
        if abs(math.cos(ang)) < 0.2:
            tx = lx - tw / 2.0
            align = "C"
        elif math.cos(ang) > 0:
            tx = lx - 1.5
            align = "L"
        else:
            tx = lx - tw + 1.5
            align = "R"
        tx = max(x + 1.5, min(x + w - tw - 1.5, tx))
        ty = ly - 2.0 if math.sin(ang) < 0 else ly - 1.2
        pdf.set_xy(tx, ty)
        pdf.cell(tw, 3.6, txt, align=align)

    # Legend at bottom
    pdf.set_font("Helvetica", "", 6.5)
    pdf.set_fill_color(*CARBON_BLUE)
    pdf.rect(x + 6, y + h - 6.2, 3.2, 2.2, style="F")
    pdf.set_xy(x + 10.5, y + h - 6.8)
    pdf.set_text_color(*CARBON_BODY)
    pdf.cell(28, 3.5, "Candidate Score")

    pdf.set_draw_color(148, 163, 184)
    pdf.set_line_width(0.45)
    pdf.line(x + 42, y + h - 5.1, x + 46, y + h - 5.1)
    pdf.set_xy(x + 47.5, y + h - 6.8)
    pdf.cell(30, 3.5, "Target Benchmark (7.5)")


def _draw_competency_bars(
    pdf: FPDF,
    x: float,
    y: float,
    w: float,
    analytics: CandidateAnalytics,
) -> float:
    """Draw a full-width horizontal competency bar chart with benchmark marker."""
    metrics = analytics.competencies
    row_h = 7.4
    card_h = 14.0 + len(metrics) * row_h

    pdf.set_fill_color(255, 255, 255)
    pdf.set_draw_color(*CARBON_BORDER)
    pdf.set_line_width(0.25)
    pdf.rect(x, y, w, card_h, style="DF", round_corners=True, corner_radius=2.0)

    pdf.set_xy(x + 4.5, y + 3.2)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_text_color(*CARBON_DARK)
    title = (
        "Candidate Competency Breakdown vs. Target Bar"
        if analytics.mode != "Prep Plan"
        else "Baseline Skill Coverage vs. Target Interview Bar"
    )
    pdf.cell(w - 45, 4.5, title, border=0)

    pdf.set_xy(x + w - 42, y + 3.2)
    pdf.set_font("Helvetica", "", 6.8)
    pdf.set_text_color(*CARBON_MUTED)
    note = "Derived from profile" if analytics.is_estimated else "Scored by watsonx"
    pdf.cell(38, 4.5, note, align="R")

    lbl_w = 40.0
    val_w = 18.0
    bar_x = x + 4.5 + lbl_w
    bar_w = w - 9.0 - lbl_w - val_w
    top_y = y + 10.5

    # Benchmark vertical guide line (at 7.5 / 10)
    bench_x = bar_x + bar_w * 0.75
    pdf.set_draw_color(148, 163, 184)
    pdf.set_line_width(0.3)
    for dy in range(0, int(len(metrics) * row_h) - 1, 2):
        pdf.line(bench_x, top_y + dy, bench_x, top_y + dy + 1.1)

    for idx, metric in enumerate(metrics):
        ry = top_y + idx * row_h
        pdf.set_xy(x + 4.5, ry + 0.5)
        pdf.set_font("Helvetica", "B", 7.8)
        pdf.set_text_color(*CARBON_BODY)
        pdf.cell(lbl_w - 2, 4.5, _latin1_safe(metric.label[:22]))

        # Track
        pdf.set_fill_color(*CARBON_TRACK)
        pdf.rect(bar_x, ry + 1.0, bar_w, 3.8, style="F", round_corners=True, corner_radius=1.0)

        # Fill bar
        fill_w = max(2.5, bar_w * (metric.score / 10.0))
        if metric.score >= 8.0:
            bar_rgb = CARBON_TEAL
        elif metric.score >= 6.5:
            bar_rgb = CARBON_BLUE
        elif metric.score >= 5.0:
            bar_rgb = CARBON_AMBER
        else:
            bar_rgb = CARBON_WARN_FG

        pdf.set_fill_color(*bar_rgb)
        pdf.rect(bar_x, ry + 1.0, fill_w, 3.8, style="F", round_corners=True, corner_radius=1.0)

        # Score readout
        pdf.set_xy(bar_x + bar_w + 2, ry + 0.5)
        pdf.set_font("Helvetica", "B", 7.8)
        pdf.set_text_color(*bar_rgb)
        pdf.cell(val_w - 2, 4.5, f"{metric.score:.1f} / 10", align="R")

    return y + card_h


def _draw_secondary_chart(
    pdf: FPDF,
    x: float,
    y: float,
    w: float,
    analytics: CandidateAnalytics,
) -> float:
    """Draw Q-by-Q trajectory chart (Interview) or 14-Day Study Allocation chart (Prep Plan)."""
    if analytics.mode != "Prep Plan" and len(analytics.question_scores) >= 2:
        q_pts = analytics.question_scores
        card_h = 42.0
        _ensure_space(pdf, card_h + 4)
        y = pdf.get_y()

        pdf.set_fill_color(255, 255, 255)
        pdf.set_draw_color(*CARBON_BORDER)
        pdf.set_line_width(0.25)
        pdf.rect(x, y, w, card_h, style="DF", round_corners=True, corner_radius=2.0)

        pdf.set_xy(x + 4.5, y + 3.0)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_text_color(*CARBON_DARK)
        pdf.cell(w - 9, 4.5, "Question-by-Question Performance Trajectory")

        gx = x + 13.0
        gy = y + 10.5
        gw = w - 22.0
        gh = 21.0

        # Grid lines at 4, 7, 10
        pdf.set_font("Helvetica", "", 6.2)
        for val in (2, 5, 8, 10):
            ly = gy + gh - (gh * val / 10.0)
            pdf.set_draw_color(230, 235, 242)
            pdf.set_line_width(0.18)
            pdf.line(gx, ly, gx + gw, ly)
            pdf.set_xy(x + 2, ly - 1.8)
            pdf.set_text_color(*CARBON_MUTED)
            pdf.cell(9, 3.6, str(val), align="R")

        n = len(q_pts)
        plot_x = gx + 9.0
        plot_w = max(20.0, gw - 16.0)
        coords: list[tuple[float, float]] = []
        for idx, qp in enumerate(q_pts):
            px = plot_x + (plot_w * idx / max(n - 1, 1)) if n > 1 else plot_x + plot_w / 2.0
            py = gy + gh - (gh * qp.score / 10.0)
            coords.append((px, py))

        # Shaded area polygon under trajectory
        area_poly = [(coords[0][0], gy + gh)] + coords + [(coords[-1][0], gy + gh)]
        pdf.set_fill_color(228, 240, 255)
        pdf.polygon(area_poly, style="F")

        # Line segments
        pdf.set_draw_color(*CARBON_BLUE)
        pdf.set_line_width(0.65)
        for idx in range(len(coords) - 1):
            pdf.line(coords[idx][0], coords[idx][1], coords[idx + 1][0], coords[idx + 1][1])

        # Dots & labels
        for idx, (px, py) in enumerate(coords):
            qp = q_pts[idx]
            pdf.set_fill_color(*CARBON_TEAL if qp.score >= 7.5 else CARBON_BLUE)
            pdf.circle(px, py, 1.15, style="F")

            pdf.set_xy(px - 7, py - 4.6)
            pdf.set_font("Helvetica", "B", 6.8)
            pdf.set_text_color(*CARBON_DARK)
            pdf.cell(14, 3.6, f"{qp.score:.1f}", align="C")

            pdf.set_xy(px - 9, gy + gh + 1.5)
            pdf.set_font("Helvetica", "B", 7.0)
            pdf.set_text_color(*CARBON_BODY)
            pdf.cell(18, 3.5, qp.label, align="C")

            pdf.set_xy(px - 9, gy + gh + 4.8)
            pdf.set_font("Helvetica", "", 5.8)
            pdf.set_text_color(*CARBON_MUTED)
            pdf.cell(18, 3.0, f"{qp.words}w", align="C")

        return y + card_h

    if analytics.study_allocation:
        alloc = analytics.study_allocation
        card_h = 28.0
        _ensure_space(pdf, card_h + 4)
        y = pdf.get_y()

        pdf.set_fill_color(255, 255, 255)
        pdf.set_draw_color(*CARBON_BORDER)
        pdf.set_line_width(0.25)
        pdf.rect(x, y, w, card_h, style="DF", round_corners=True, corner_radius=2.0)

        pdf.set_xy(x + 4.5, y + 3.0)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_text_color(*CARBON_DARK)
        pdf.cell(w - 9, 4.5, "Recommended 14-Day Study Effort Distribution (Gap-Weighted)")

        palette = [
            (15, 98, 254),
            (0, 125, 121),
            (69, 137, 255),
            (8, 145, 178),
            (105, 41, 196),
        ]
        bar_x = x + 4.5
        bar_w = w - 9.0
        bar_y = y + 9.5
        cur_x = bar_x
        total_pct = sum(p for _, p in alloc) or 100.0
        for idx, (lbl, pct) in enumerate(alloc):
            seg_w = bar_w * (pct / total_pct)
            rgb = palette[idx % len(palette)]
            pdf.set_fill_color(*rgb)
            pdf.rect(cur_x, bar_y, seg_w, 6.2, style="F")
            if seg_w >= 14.0:
                pdf.set_xy(cur_x, bar_y + 1.2)
                pdf.set_font("Helvetica", "B", 6.8)
                pdf.set_text_color(255, 255, 255)
                pdf.cell(seg_w, 3.8, f"{pct:.0f}%", align="C")
            cur_x += seg_w

        # Legend row
        leg_x = x + 4.5
        leg_y = y + 18.2
        col_step = (w - 9.0) / max(len(alloc), 1)
        for idx, (lbl, pct) in enumerate(alloc):
            rgb = palette[idx % len(palette)]
            lx = leg_x + idx * col_step
            pdf.set_fill_color(*rgb)
            pdf.rect(lx, leg_y + 0.7, 2.5, 2.5, style="F")
            pdf.set_xy(lx + 3.2, leg_y)
            pdf.set_font("Helvetica", "", 6.0)
            pdf.set_text_color(*CARBON_BODY)
            short = lbl[:16]
            pdf.cell(col_step - 3.6, 3.6, _latin1_safe(f"{short} {pct:.0f}%"))

        return y + card_h

    return y


def _render_kpi_cards(
    pdf: FPDF,
    analytics: CandidateAnalytics,
    qa_log: list[dict[str, str]] | None,
    proctor_warnings: int,
) -> None:
    """Draw 4 side-by-side Carbon KPI cards."""
    _ensure_space(pdf, 24)
    y = pdf.get_y()
    gap = 3.2
    card_w = (pdf.epw - gap * 3) / 4.0
    card_h = 18.5

    answered_cnt = sum(1 for item in (qa_log or []) if (item.get("answer") or "").strip())
    total_q = len(qa_log or [])

    if analytics.mode == "Prep Plan":
        cards = [
            ("READINESS INDEX", f"{analytics.overall_score:.1f} / 10", analytics.tier_label, analytics.tier_rgb),
            ("CORE PILLARS", f"{len(analytics.competencies)} Domains", "Role-Weighted Bar", CARBON_BLUE),
            ("STUDY HORIZON", "14 Days", "Structured Plan", CARBON_TEAL),
            ("TARGET BAR", "7.8 / 10", f"Delta: {analytics.overall_score - 7.8:+.1f}", CARBON_NAVY),
        ]
    else:
        if analytics.termination_reason:
            int_val = "0%"
            int_sub = f"Terminated ({analytics.tab_warnings} Tab)"
            int_color = (218, 30, 40)
        elif analytics.tab_warnings > 0:
            int_val = f"{analytics.integrity_pct:.0f}%" if analytics.proctoring_active else "Tab Alert"
            int_sub = f"{analytics.tab_warnings} Tab Switch(es)"
            int_color = CARBON_WARN_FG
        elif not analytics.proctoring_active:
            int_val = "N/A"
            int_sub = "Camera Off"
            int_color = CARBON_MUTED
        else:
            int_val = f"{analytics.integrity_pct:.0f}%"
            int_color = CARBON_TEAL if proctor_warnings == 0 else CARBON_WARN_FG
            int_sub = "0 Gaze Alerts" if proctor_warnings == 0 else f"{proctor_warnings} Alert(s)"
        cards = [
            ("OVERALL RATING", f"{analytics.overall_score:.1f} / 10", analytics.tier_label, analytics.tier_rgb),
            ("COMPLETION", f"{answered_cnt} / {max(total_q, answered_cnt)}", "Questions Answered", CARBON_BLUE),
            ("INTEGRITY", int_val, int_sub, int_color),
            ("BENCHMARK", "7.5 / 10", f"Delta: {analytics.overall_score - 7.5:+.1f}", CARBON_NAVY),
        ]

    for idx, (kicker, big_val, sub_txt, top_rgb) in enumerate(cards):
        cx = pdf.l_margin + idx * (card_w + gap)
        pdf.set_fill_color(255, 255, 255)
        pdf.set_draw_color(*CARBON_BORDER)
        pdf.set_line_width(0.25)
        pdf.rect(cx, y, card_w, card_h, style="DF", round_corners=True, corner_radius=1.8)
        pdf.set_fill_color(*top_rgb)
        pdf.rect(cx, y, card_w, 1.5, style="F")

        pdf.set_xy(cx + 3.0, y + 3.0)
        pdf.set_font("Helvetica", "B", 6.5)
        pdf.set_text_color(*CARBON_MUTED)
        pdf.cell(card_w - 6, 3.2, _latin1_safe(kicker))

        pdf.set_xy(cx + 3.0, y + 6.8)
        pdf.set_font("Helvetica", "B", 11.5)
        pdf.set_text_color(*CARBON_DARK)
        pdf.cell(card_w - 6, 5.5, _latin1_safe(big_val))

        pdf.set_xy(cx + 3.0, y + 12.8)
        pdf.set_font("Helvetica", "B", 6.8)
        pdf.set_text_color(*top_rgb)
        pdf.cell(card_w - 6, 3.6, _latin1_safe(sub_txt))

    pdf.set_xy(pdf.l_margin, y + card_h + 4.5)


def _render_skill_chips(pdf: FPDF, skills: str) -> None:
    """Render comma-separated candidate skills as wrapped rounded chips."""
    tokens = [s.strip() for s in (skills or "").split(",") if s.strip()]
    if not tokens:
        _write_wrapped(pdf, "-", line_h=5.0, indent=28)
        return

    x = pdf.l_margin + 28.0
    y = pdf.get_y()
    max_x = pdf.l_margin + pdf.epw - 2.0
    pdf.set_font("Helvetica", "B", 7.2)

    for tok in tokens[:18]:
        safe_tok = _latin1_safe(tok)
        chip_w = min(max_x - (pdf.l_margin + 28.0), pdf.get_string_width(safe_tok) + 5.2)
        if x + chip_w > max_x:
            x = pdf.l_margin + 28.0
            y += 5.8
            _ensure_space(pdf, 8)
            y = min(y, pdf.get_y() + 5.8) if pdf.get_y() < 25 else y

        pdf.set_fill_color(*CARBON_BLUE_LIGHT)
        pdf.set_draw_color(*CARBON_BLUE_SOFT)
        pdf.set_line_width(0.2)
        pdf.rect(x, y, chip_w, 4.6, style="DF", round_corners=True, corner_radius=1.2)
        pdf.set_xy(x, y + 0.5)
        pdf.set_text_color(0, 67, 206)
        pdf.cell(chip_w, 3.6, safe_tok, align="C")
        x += chip_w + 1.8

    pdf.set_xy(pdf.l_margin, y + 6.8)


def _compute_table_col_widths(rows: list[list[str]], total_w: float) -> list[float]:
    """Compute balanced column widths based on cell text lengths."""
    if not rows:
        return []
    ncols = max(len(r) for r in rows)
    weights: list[float] = []
    for c_idx in range(ncols):
        max_len = 4
        for r in rows:
            if c_idx < len(r):
                longest_line = max((len(ln) for ln in r[c_idx].splitlines()), default=0)
                avg_len = len(r[c_idx])
                max_len = max(max_len, min(65, int(avg_len * 0.45 + longest_line * 0.55)))
        weights.append(float(max_len))

    total_weight = sum(weights) or float(ncols)
    raw_widths = [(w / total_weight) * total_w for w in weights]

    # Clamp minimum column width so short ID columns remain readable
    min_col = min(14.0, total_w / ncols)
    adjusted = [max(min_col, cw) for cw in raw_widths]
    scale = total_w / sum(adjusted)
    return [cw * scale for cw in adjusted]


def _render_markdown_table(pdf: FPDF, table_lines: list[str]) -> None:
    """Parse Markdown pipe table lines into a styled multi-page fpdf2 Table."""
    parsed_rows: list[list[str]] = []
    for raw in table_lines:
        stripped = raw.strip()
        if re.match(r"^\|?[\s:\-|]+\|?$", stripped) and "-" in stripped:
            continue
        inner = stripped.strip("|")
        cells = [_clean_html_and_inline_md(c.strip(), preserve_newlines=True) for c in inner.split("|")]
        if any(cells):
            parsed_rows.append(cells)

    if not parsed_rows:
        return

    ncols = max(len(r) for r in parsed_rows)
    norm_rows: list[list[str]] = []
    for r in parsed_rows:
        padded = r + [""] * (ncols - len(r))
        norm_rows.append([_latin1_safe(c) for c in padded[:ncols]])

    col_widths = _compute_table_col_widths(norm_rows, pdf.epw)

    # Break overly long unbroken tokens inside cells so fpdf2 table never overflows
    for r_idx, row in enumerate(norm_rows):
        for c_idx, cell_txt in enumerate(row):
            max_cell_w = max(col_widths[c_idx] - 5.0, 10.0)
            pdf.set_font("Helvetica", "B" if r_idx == 0 else "", 8.0)
            norm_rows[r_idx][c_idx] = _break_long_tokens(pdf, cell_txt, max_cell_w)

    _ensure_space(pdf, 24)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "", 8.0)
    pdf.set_text_color(*CARBON_BODY)
    pdf.set_draw_color(*CARBON_BORDER)
    pdf.set_line_width(0.22)

    headings_style = FontFace(
        emphasis="BOLD",
        color=(255, 255, 255),
        fill_color=CARBON_BLUE,
        size_pt=8.2,
    )
    odd_row_style = FontFace(fill_color=(255, 255, 255), color=CARBON_BODY, size_pt=7.8)
    even_row_style = FontFace(fill_color=CARBON_ROW_ALT, color=CARBON_BODY, size_pt=7.8)

    with pdf.table(
        col_widths=tuple(col_widths),
        headings_style=headings_style,
        borders_layout=TableBordersLayout.HORIZONTAL_LINES,
        cell_fill_mode="ROWS",
        cell_fill_color=CARBON_ROW_ALT,
        line_height=4.4,
        padding=(2.2, 2.4, 2.2, 2.4),
        first_row_as_headings=True,
        repeat_headings=1,
    ) as table:
        for r_idx, row_vals in enumerate(norm_rows):
            row_style = None if r_idx == 0 else (odd_row_style if r_idx % 2 == 1 else even_row_style)
            table_row = table.row(style=row_style)
            for cell_val in row_vals:
                table_row.cell(cell_val)

    pdf.ln(3.5)


def _render_markdown_body(pdf: FPDF, content: str) -> None:
    """Render full Markdown content cleanly, handling tables, <br>, headings, lists, and code."""
    lines = (content or "").splitlines()
    idx = 0
    in_code_block = False
    code_lines: list[str] = []

    def _flush_code_block() -> None:
        nonlocal code_lines
        if not code_lines:
            return
        block_text = "\n".join(code_lines)
        _ensure_space(pdf, 16)
        pdf.set_fill_color(*CARBON_BG_LIGHT)
        pdf.set_draw_color(*CARBON_BORDER)
        pdf.set_font("Courier", "", 8.0)
        pdf.set_text_color(*CARBON_DARK)
        safe_code = _break_long_tokens(pdf, _latin1_safe(block_text), pdf.epw - 8)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(
            pdf.epw,
            4.5,
            safe_code,
            border=1,
            fill=True,
            padding=(2.5, 3.0),
            new_x="LMARGIN",
            new_y="NEXT",
        )
        pdf.ln(2.5)
        code_lines = []

    while idx < len(lines):
        stripped = lines[idx].strip()

        if stripped.startswith("```"):
            if in_code_block:
                _flush_code_block()
                in_code_block = False
            else:
                in_code_block = True
                code_lines = []
            idx += 1
            continue

        if in_code_block:
            code_lines.append(lines[idx].rstrip())
            idx += 1
            continue

        # Detect consecutive Markdown table rows
        if "|" in stripped and (
            (stripped.startswith("|") and stripped.endswith("|"))
            or (
                idx + 1 < len(lines)
                and re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", lines[idx + 1])
                and "-" in lines[idx + 1]
            )
        ):
            table_buf: list[str] = []
            while idx < len(lines) and "|" in lines[idx].strip() and lines[idx].strip():
                table_buf.append(lines[idx])
                idx += 1
            _render_markdown_table(pdf, table_buf)
            continue

        if not stripped:
            pdf.ln(2.0)
            idx += 1
            continue

        # Horizontal rule
        if re.match(r"^[-*_]{3,}$", stripped):
            pdf.set_draw_color(*CARBON_BORDER)
            pdf.set_line_width(0.25)
            y = pdf.get_y()
            pdf.line(pdf.l_margin, y, pdf.l_margin + pdf.epw, y)
            pdf.ln(3.0)
            idx += 1
            continue

        # Headings: handles both "## Title" and "1. ## Title"
        hm = re.match(r"^(\d+\.\s*)?(#{1,4})\s+(.*)", stripped)
        if hm:
            prefix = hm.group(1) or ""
            depth = len(hm.group(2))
            heading_txt = _clean_html_and_inline_md(f"{prefix}{hm.group(3)}")
            _ensure_space(pdf, 14)
            pdf.ln(2.5)

            y = pdf.get_y()
            if depth <= 2:
                pdf.set_fill_color(*CARBON_BLUE)
                pdf.rect(pdf.l_margin, y + 0.6, 1.8, 5.0, style="F")
                pdf.set_font("Helvetica", "B", 11.2 if depth == 1 else 10.2)
                pdf.set_text_color(*CARBON_NAVY)
                _write_wrapped(pdf, heading_txt, line_h=5.6, indent=4.0)
                pdf.set_draw_color(*CARBON_BORDER)
                pdf.set_line_width(0.2)
                pdf.line(pdf.l_margin, pdf.get_y() + 0.6, pdf.l_margin + pdf.epw, pdf.get_y() + 0.6)
                pdf.ln(1.8)
            else:
                pdf.set_font("Helvetica", "B", 9.5)
                pdf.set_text_color(*CARBON_BLUE)
                _write_wrapped(pdf, heading_txt, line_h=5.2)
                pdf.ln(0.8)

            pdf.set_font("Helvetica", "", 9.0)
            pdf.set_text_color(*CARBON_BODY)
            idx += 1
            continue

        # Blockquote
        if stripped.startswith(">"):
            quote_txt = _clean_html_and_inline_md(stripped.lstrip(">").strip())
            _ensure_space(pdf, 10)
            y = pdf.get_y()
            pdf.set_fill_color(*CARBON_BLUE_LIGHT)
            pdf.set_text_color(*CARBON_NAVY)
            pdf.set_font("Helvetica", "I", 8.8)
            pdf.set_x(pdf.l_margin + 2.5)
            pdf.multi_cell(
                pdf.epw - 2.5,
                4.8,
                _break_long_tokens(pdf, _latin1_safe(quote_txt), pdf.epw - 8),
                border=0,
                fill=True,
                padding=(1.8, 2.5),
                new_x="LMARGIN",
                new_y="NEXT",
            )
            end_y = pdf.get_y()
            pdf.set_fill_color(*CARBON_BLUE)
            pdf.rect(pdf.l_margin, y, 1.5, max(4.8, end_y - y), style="F")
            pdf.ln(1.5)
            idx += 1
            continue

        # Bullets
        if stripped.startswith(("- ", "* ", "\u2022 ")):
            bullet_txt = _clean_html_and_inline_md(stripped[2:].strip())
            pdf.set_font("Helvetica", "", 8.9)
            pdf.set_text_color(*CARBON_BODY)
            _write_wrapped(pdf, f"-  {bullet_txt}", line_h=5.0, indent=4.5)
            idx += 1
            continue

        # Numbered lists
        num_match = re.match(r"^(\d+\.)\s+(.*)", stripped)
        if num_match:
            item_txt = _clean_html_and_inline_md(num_match.group(2))
            pdf.set_font("Helvetica", "", 8.9)
            pdf.set_text_color(*CARBON_BODY)
            _write_wrapped(pdf, f"{num_match.group(1)}  {item_txt}", line_h=5.0, indent=3.5)
            idx += 1
            continue

        # Bold stand-alone callout line
        if re.match(r"^\*\*(.+)\*\*$", stripped):
            pdf.set_font("Helvetica", "B", 9.0)
            pdf.set_text_color(*CARBON_DARK)
            _write_wrapped(pdf, _clean_html_and_inline_md(stripped), line_h=5.2)
            pdf.set_font("Helvetica", "", 9.0)
            pdf.set_text_color(*CARBON_BODY)
            idx += 1
            continue

        # Regular paragraph
        pdf.set_font("Helvetica", "", 9.0)
        pdf.set_text_color(*CARBON_BODY)
        _write_wrapped(pdf, _clean_html_and_inline_md(stripped), line_h=5.1)
        idx += 1

    if in_code_block:
        _flush_code_block()


def build_pdf_report(
    name: str,
    role: str,
    exp: str,
    skills: str,
    mode: str,
    content: str,
    qa_log: list[dict[str, str]] | None = None,
    proctor_warnings: int = 0,
    proctor_events: list[dict[str, Any]] | None = None,
    followups: list[dict[str, str]] | None = None,
    video_metrics: dict[str, Any] | None = None,
    proctoring_active: bool = True,
    tab_warnings: int = 0,
    termination_reason: str = "",
) -> bytes:
    """Generate an executive Carbon-styled PDF report with vector rating charts and styled tables."""
    analytics = build_candidate_analytics(
        role=role,
        exp=exp,
        skills=skills,
        mode=mode,
        content=content,
        qa_log=qa_log,
        proctor_warnings=proctor_warnings,
        video_metrics=video_metrics,
        proctoring_active=proctoring_active,
        tab_warnings=tab_warnings,
        termination_reason=termination_reason,
    )

    class CarbonPDF(FPDF):
        def header(self) -> None:
            if self.page_no() > 1:
                self.set_fill_color(*CARBON_NAVY)
                self.rect(0, 0, 210, 9.5, style="F")
                self.set_fill_color(*CARBON_BLUE)
                self.rect(0, 9.5, 210, 0.8, style="F")
                self.set_xy(16, 2.3)
                self.set_font("Helvetica", "B", 7.5)
                self.set_text_color(255, 255, 255)
                self.cell(90, 4.5, "CADENCE AI  |  IBM watsonx Orchestrate")
                self.set_font("Helvetica", "", 7.2)
                self.set_text_color(180, 198, 224)
                self.cell(
                    self.epw - 90,
                    4.5,
                    _latin1_safe(f"{name or 'Candidate'}  -  {role or 'Interview Prep'}"),
                    align="R",
                )
                self.set_y(15)

        def footer(self) -> None:
            self.set_y(-12)
            self.set_draw_color(*CARBON_BORDER)
            self.set_line_width(0.2)
            self.line(self.l_margin, self.h - 13, self.l_margin + self.epw, self.h - 13)
            self.set_font("Helvetica", "I", 7.3)
            self.set_text_color(*CARBON_MUTED)
            self.set_x(self.l_margin)
            self.cell(
                self.epw,
                6,
                _latin1_safe(
                    f"CADENCE AI Interview Dossier  |  IBM watsonx Orchestrate  |  Page {self.page_no()} of {{nb}}"
                ),
                border=0,
                align="C",
            )

    pdf = CarbonPDF()
    pdf.alias_nb_pages()
    pdf.set_margins(16, 16, 16)
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()

    # ── Executive Cover Header Banner ──
    pdf.set_fill_color(*CARBON_NAVY)
    pdf.rect(0, 0, 210, 42, style="F")
    pdf.set_fill_color(*CARBON_BLUE)
    pdf.rect(0, 42, 148, 2.2, style="F")
    pdf.set_fill_color(*CARBON_TEAL)
    pdf.rect(148, 42, 62, 2.2, style="F")

    # Geometric brand mark
    pdf.set_fill_color(*CARBON_BLUE)
    pdf.rect(16, 8.5, 7.5, 7.5, style="F", round_corners=True, corner_radius=1.4)
    pdf.set_xy(16, 10.2)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(7.5, 4.2, "C", align="C")

    pdf.set_xy(26, 9.8)
    pdf.set_font("Helvetica", "B", 8.0)
    pdf.set_text_color(120, 169, 255)
    pdf.cell(120, 4.5, "CADENCE AI  //  AUTONOMOUS INTERVIEW AGENT")

    # Report classification pill
    pdf.set_fill_color(28, 44, 70)
    pdf.rect(146, 8.5, 48, 6.2, style="F", round_corners=True, corner_radius=1.2)
    pdf.set_xy(146, 9.7)
    pdf.set_font("Helvetica", "B", 7.0)
    pdf.set_text_color(167, 240, 186)
    badge_txt = "ASSESSMENT DOSSIER" if mode != "Prep Plan" else "READINESS ROADMAP"
    pdf.cell(48, 3.8, badge_txt, align="C")

    pdf.set_xy(16, 18.5)
    pdf.set_font("Helvetica", "B", 18.5)
    pdf.set_text_color(255, 255, 255)
    report_title = (
        "Interview Preparation Roadmap"
        if mode == "Prep Plan"
        else "Candidate Evaluation Scorecard"
    )
    pdf.cell(0, 9.5, _latin1_safe(report_title), new_x="LMARGIN", new_y="NEXT")

    pdf.set_x(16)
    pdf.set_font("Helvetica", "", 8.8)
    pdf.set_text_color(198, 210, 226)
    now_str = dt.datetime.now().strftime("%d %B %Y, %H:%M")
    sub_line = f"{name or 'Candidate'}  |  {role or 'Target Role'}  |  {now_str}  |  IBM watsonx Orchestrate"
    pdf.cell(0, 5.5, _latin1_safe(sub_line))
    pdf.set_y(49)

    # ── Candidate Profile Card ──
    card_y = pdf.get_y()
    pdf.set_fill_color(*CARBON_BG_LIGHT)
    pdf.set_draw_color(*CARBON_BORDER)
    pdf.set_line_width(0.25)
    pdf.rect(pdf.l_margin, card_y, pdf.epw, 16.5, style="DF", round_corners=True, corner_radius=1.8)
    pdf.set_fill_color(*CARBON_BLUE)
    pdf.rect(pdf.l_margin, card_y, 2.2, 16.5, style="F")

    col_lbl = 26.0
    col_val = (pdf.epw / 2.0) - col_lbl - 4.0
    profile_rows = [
        ("Candidate", name or "-", "Target Role", role or "-"),
        ("Experience", exp or "-", "Session Mode", mode),
    ]
    pdf.set_y(card_y + 2.4)
    for lbl1, val1, lbl2, val2 in profile_rows:
        pdf.set_x(pdf.l_margin + 5.0)
        pdf.set_text_color(*CARBON_MUTED)
        pdf.set_font("Helvetica", "B", 8.2)
        pdf.cell(col_lbl, 5.8, _latin1_safe(f"{lbl1}:"), border=0)
        pdf.set_text_color(*CARBON_DARK)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.cell(col_val, 5.8, _latin1_safe(val1)[:48], border=0)
        pdf.cell(4, 5.8, "", border=0)
        pdf.set_text_color(*CARBON_MUTED)
        pdf.set_font("Helvetica", "B", 8.2)
        pdf.cell(col_lbl, 5.8, _latin1_safe(f"{lbl2}:"), border=0)
        pdf.set_text_color(*CARBON_DARK)
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.cell(col_val, 5.8, _latin1_safe(val2)[:48], border=0)
        pdf.ln(5.8)

    pdf.set_y(card_y + 19.5)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "B", 8.2)
    pdf.set_text_color(*CARBON_MUTED)
    pdf.cell(28, 5.0, "Key Skills:")
    _render_skill_chips(pdf, skills)
    pdf.ln(1.5)

    # ── KPI Strip & Visual Rating Graphs ──
    _render_kpi_cards(pdf, analytics, qa_log, proctor_warnings)

    _section_banner(
        pdf,
        "Candidate Rating & Visual Analytics",
        subtitle="Multi-axis competency profile benchmarked against target role expectations",
        fill_rgb=CARBON_NAVY,
        accent_rgb=CARBON_TEAL,
    )

    _ensure_space(pdf, 72)
    charts_y = pdf.get_y()
    gap = 4.0
    left_w = 72.0
    right_w = pdf.epw - left_w - gap
    gauge_sub = "Readiness Rating" if mode == "Prep Plan" else "Overall Score"
    _draw_donut_gauge(
        pdf,
        x=pdf.l_margin,
        y=charts_y,
        w=left_w,
        h=68.0,
        score=analytics.overall_score,
        tier_label=analytics.tier_label,
        accent_rgb=analytics.tier_rgb,
        subtitle=gauge_sub,
    )
    _draw_radar_chart(
        pdf,
        x=pdf.l_margin + left_w + gap,
        y=charts_y,
        w=right_w,
        h=68.0,
        analytics=analytics,
    )
    pdf.set_y(charts_y + 72.0)

    _ensure_space(pdf, 55)
    next_y = _draw_competency_bars(pdf, pdf.l_margin, pdf.get_y(), pdf.epw, analytics)
    pdf.set_y(next_y + 4.0)

    end_chart_y = _draw_secondary_chart(pdf, pdf.l_margin, pdf.get_y(), pdf.epw, analytics)
    if end_chart_y > pdf.get_y():
        pdf.set_y(end_chart_y + 5.0)

    # ── Proctoring Summary (Live Interview only) ──
    if mode != "Prep Plan":
        _ensure_space(pdf, 16)
        if termination_reason:
            status_txt = f"Interview Terminated: {termination_reason}"
            pdf.set_fill_color(255, 241, 241)
            pdf.set_text_color(162, 25, 31)
        elif not analytics.proctoring_active:
            status_txt = "Proctoring Integrity: Camera disabled / Practice Mode (not proctored)"
            pdf.set_fill_color(*CARBON_BG_LIGHT)
            pdf.set_text_color(*CARBON_MUTED)
        elif proctor_warnings > 0:
            status_txt = f"Proctoring Integrity: {proctor_warnings} gaze/presence alert(s) recorded"
            pdf.set_fill_color(*CARBON_WARN_BG)
            pdf.set_text_color(*CARBON_WARN_FG)
        else:
            status_txt = "Proctoring Integrity: Clean session (0 gaze/presence alerts)"
            pdf.set_fill_color(*CARBON_TEAL_LIGHT)
            pdf.set_text_color(*CARBON_TEAL)
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "B", 8.8)
        pdf.cell(
            pdf.epw,
            7.2,
            _latin1_safe(f"  {status_txt}"),
            border=0,
            fill=True,
            new_x="LMARGIN",
            new_y="NEXT",
        )
        if tab_warnings > 0:
            pdf.ln(1.2)
            pdf.set_fill_color(*CARBON_WARN_BG)
            pdf.set_text_color(*CARBON_WARN_FG)
            pdf.set_font("Helvetica", "B", 8.4)
            tab_line = (
                f"  Tab-Switch Proctoring: {tab_warnings} tab/window switch violation(s) recorded "
                f"(score penalty applied: -{analytics.tab_penalty:.1f})"
            )
            pdf.set_x(pdf.l_margin)
            pdf.cell(pdf.epw, 6.6, _latin1_safe(tab_line), border=0, fill=True, new_x="LMARGIN", new_y="NEXT")
        if proctor_events:
            pdf.set_font("Helvetica", "", 7.8)
            pdf.set_text_color(*CARBON_MUTED)
            summary = "; ".join(
                f"{e.get('time', '')} - {e.get('label', e.get('reason', 'alert'))}"
                for e in proctor_events[:10]
            )
            _write_wrapped(pdf, f"Alert Log: {summary}", line_h=4.4, indent=2)

        if video_metrics and video_metrics.get("samples", 0) > 0:
            pdf.ln(1.8)
            pdf.set_fill_color(*CARBON_BLUE_LIGHT)
            pdf.set_text_color(*CARBON_NAVY)
            pdf.set_font("Helvetica", "B", 8.4)
            v_line = (
                f"  Video Delivery Telemetry: Eye Contact {video_metrics.get('eye_contact', 0)}%  |  "
                f"Posture Stability {video_metrics.get('posture', 0)}%  |  "
                f"Composure {video_metrics.get('engagement', 0)}%  |  "
                f"Presence {video_metrics.get('presence', 0)}%"
            )
            pdf.set_x(pdf.l_margin)
            pdf.cell(pdf.epw, 6.8, _latin1_safe(v_line), border=0, fill=True, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4.0)

    # ── Main Content (Parsed Markdown + Styled Tables) ──
    section_title = (
        "Preparation Roadmap & Study Guide"
        if mode == "Prep Plan"
        else "Detailed Evaluation & Coaching Feedback"
    )
    _section_banner(pdf, section_title)
    _render_markdown_body(pdf, content)

    # ── Follow-Up Coaching Q&A (Prep Plan) ──
    if followups:
        _ensure_space(pdf, 28)
        _section_banner(pdf, "Follow-Up AI Coaching Transcript", fill_rgb=CARBON_TEAL)
        for msg in followups:
            speaker = "Candidate Question" if msg.get("role") == "user" else "CADENCE AI Coach"
            is_user = msg.get("role") == "user"
            pdf.set_font("Helvetica", "B", 8.6)
            pdf.set_text_color(*(CARBON_BLUE if is_user else CARBON_TEAL))
            _write_wrapped(pdf, speaker, line_h=4.6)
            pdf.set_font("Helvetica", "", 8.6)
            pdf.set_text_color(*CARBON_BODY)
            _write_wrapped(
                pdf,
                _clean_html_and_inline_md(msg.get("content", "")),
                line_h=4.8,
                indent=3,
            )
            pdf.ln(2.2)

    # ── Full Q&A Transcript (Live Interview) ──
    if qa_log and any(e.get("question") or e.get("answer") for e in qa_log):
        pdf.add_page()
        _section_banner(pdf, "Full Interview Q&A Transcript", fill_rgb=CARBON_TEAL)
        for idx, entry in enumerate(qa_log, 1):
            _ensure_space(pdf, 24)
            if entry.get("question"):
                pdf.set_fill_color(*CARBON_BLUE_LIGHT)
                pdf.set_text_color(*CARBON_NAVY)
                pdf.set_font("Helvetica", "B", 8.8)
                q_clean = _clean_html_and_inline_md(entry["question"])
                pdf.set_x(pdf.l_margin)
                pdf.multi_cell(
                    pdf.epw,
                    4.9,
                    _break_long_tokens(pdf, _latin1_safe(f"Q{idx}: {q_clean}"), pdf.epw - 6),
                    border=0,
                    fill=True,
                    padding=(1.8, 2.5),
                    new_x="LMARGIN",
                    new_y="NEXT",
                )
                pdf.ln(1.2)
            if entry.get("answer"):
                pdf.set_text_color(*CARBON_DARK)
                pdf.set_font("Helvetica", "", 8.8)
                _write_wrapped(
                    pdf,
                    f"Candidate Answer: {_clean_html_and_inline_md(entry['answer'])}",
                    line_h=4.9,
                    indent=3.5,
                )
                pdf.ln(0.8)
            if entry.get("feedback"):
                pdf.set_text_color(*CARBON_TEAL)
                pdf.set_font("Helvetica", "I", 8.4)
                _write_wrapped(
                    pdf,
                    f"Interviewer Feedback: {_clean_html_and_inline_md(entry['feedback'])}",
                    line_h=4.7,
                    indent=3.5,
                )
            pdf.ln(3.2)

    return bytes(pdf.output())


def build_markdown_report(
    name: str,
    role: str,
    exp: str,
    skills: str,
    mode: str,
    content: str,
    qa_log: list[dict[str, str]] | None = None,
    followups: list[dict[str, str]] | None = None,
    proctor_warnings: int = 0,
    proctor_events: list[dict[str, Any]] | None = None,
    proctoring_active: bool = True,
    tab_warnings: int = 0,
    termination_reason: str = "",
) -> str:
    """Build a portable Markdown export of the Prep Plan or Assessment Report."""
    timestamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    title = (
        f"# Interview Preparation Plan — {name or 'Candidate'}"
        if mode == "Prep Plan"
        else f"# Candidate Evaluation Report — {name or 'Candidate'}"
    )
    lines = [
        title,
        "",
        f"- **Generated:** {timestamp}",
        f"- **Brand / Engine:** CADENCE AI · IBM watsonx Orchestrate",
        f"- **Target Role:** {role or '-'}",
        f"- **Experience:** {exp or '-'}",
        f"- **Key Skills:** {skills or '-'}",
        f"- **Mode:** {mode}",
    ]

    if mode != "Prep Plan":
        if proctoring_active:
            lines.append(f"- **Proctoring Alerts:** {proctor_warnings}")
        else:
            lines.append("- **Proctoring:** Camera Off (Not Proctored)")
        if tab_warnings > 0:
            lines.append(f"- **Tab-Switch Warnings:** {tab_warnings}")
        if termination_reason:
            lines.append(f"- **Termination Reason:** {termination_reason}")

    lines.extend(["", "---", "", content.strip()])

    if followups:
        lines.extend(["", "---", "", "## Follow-Up Coaching Q&A", ""])
        for msg in followups:
            speaker = "Candidate" if msg["role"] == "user" else "AI Coach"
            lines.append(f"### {speaker}\n\n{msg['content']}\n")

    if qa_log and any(e.get("question") or e.get("answer") for e in qa_log):
        lines.extend(["", "---", "", "## Full Q&A Transcript", ""])
        for idx, entry in enumerate(qa_log, 1):
            lines.append(f"### Question {idx}\n\n{entry.get('question', '')}\n")
            if entry.get("answer"):
                lines.append(f"**Candidate Answer:** {entry['answer']}\n")
            if entry.get("feedback"):
                lines.append(f"**Interviewer Feedback:** {entry['feedback']}\n")

    if proctor_events:
        lines.extend(["", "---", "", "## Proctoring Log", ""])
        for ev in proctor_events:
            lines.append(f"- `{ev.get('time', '')}` — {ev.get('label', ev.get('reason', ''))}")

    return "\n".join(lines).strip() + "\n"
