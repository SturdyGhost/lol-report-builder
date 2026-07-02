#!/usr/bin/env python3
"""
deep_report.py – Comprehensive, role-adaptive League of Legends player analysis report.

Usage:
    python deep_report.py --artifacts reportgen/artifacts.json \
                          --data reportgen/WhiteCustard_processed_data.json \
                          --out Reports/WhiteCustard_deep_report.pdf

    # Or with a settings file (optional – re-runs analyze.py first):
    python deep_report.py --data WhiteCustard_processed_data.json \
                          --reanalyze --settings settings.json \
                          --out Reports/WhiteCustard_deep_report.pdf
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ── ReportLab ──────────────────────────────────────────────────────────────────
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, KeepTogether, Image, HRFlowable,
)
from reportlab.pdfbase import pdfmetrics

# ── Matplotlib ─────────────────────────────────────────────────────────────────
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np

# ══════════════════════════════════════════════════════════════════════════════
# THEME
# ══════════════════════════════════════════════════════════════════════════════

class T:
    """Colour palette & layout constants."""
    PAGE      = letter
    MARGIN    = 0.60 * inch
    BODY_W    = letter[0] - 2 * 0.60 * inch   # usable width

    # Brand colours
    NAVY      = colors.HexColor("#1E2D40")
    BLUE      = colors.HexColor("#2563EB")
    CYAN      = colors.HexColor("#0EA5E9")
    GOLD      = colors.HexColor("#F59E0B")
    GREEN     = colors.HexColor("#10B981")
    RED       = colors.HexColor("#EF4444")
    ORANGE    = colors.HexColor("#F97316")
    PURPLE    = colors.HexColor("#8B5CF6")

    # Neutrals
    LIGHT     = colors.HexColor("#F1F5F9")
    LIGHTER   = colors.HexColor("#F8FAFC")
    GRAY      = colors.HexColor("#475569")
    GRAY2     = colors.HexColor("#94A3B8")
    BORDER    = colors.HexColor("#CBD5E1")
    WHITE     = colors.white
    BLACK     = colors.black

    # Grade colours
    GRADE_A   = colors.HexColor("#D1FAE5")
    GRADE_B   = colors.HexColor("#DBEAFE")
    GRADE_C   = colors.HexColor("#FEF9C3")
    GRADE_D   = colors.HexColor("#FEE2E2")
    GRADE_F   = colors.HexColor("#FCE7F3")

    # Chart palette
    CHART_COLORS = ["#2563EB", "#F59E0B", "#10B981", "#EF4444", "#8B5CF6", "#0EA5E9"]


def build_styles() -> dict:
    base = getSampleStyleSheet()
    ss = {}

    def add(name, parent_name="BodyText", **kw):
        ss[name] = ParagraphStyle(name=name, parent=base[parent_name], **kw)

    add("H1",       "Heading1", fontSize=22, leading=27, spaceAfter=6,  textColor=T.NAVY, fontName="Helvetica-Bold")
    add("H2",       "Heading2", fontSize=14, leading=18, spaceBefore=10, spaceAfter=4,  textColor=T.NAVY, fontName="Helvetica-Bold")
    add("H3",       "Heading2", fontSize=11, leading=14, spaceBefore=6,  spaceAfter=3,  textColor=T.GRAY, fontName="Helvetica-Bold")
    add("Body",     "BodyText", fontSize=9.5, leading=13.5, spaceAfter=5)
    add("BodyBold", "BodyText", fontSize=9.5, leading=13.5, spaceAfter=5, fontName="Helvetica-Bold")
    add("Small",    "BodyText", fontSize=8.4, leading=11,   spaceAfter=3,  textColor=T.GRAY)
    add("Caption",  "BodyText", fontSize=8.0, leading=10.5, spaceAfter=2,  textColor=T.GRAY2, alignment=1)
    add("KPI",      "BodyText", fontSize=11,  leading=14,   spaceAfter=3,  fontName="Helvetica-Bold", textColor=T.NAVY)
    add("Tag",      "BodyText", fontSize=9.0, leading=12,   spaceAfter=2,  textColor=T.NAVY)
    add("Cover",    "Heading1", fontSize=32, leading=38, spaceAfter=8,  textColor=T.WHITE, fontName="Helvetica-Bold", alignment=1)
    add("CoverSub", "BodyText", fontSize=13, leading=18, spaceAfter=4,  textColor=T.LIGHT, alignment=1)

    return ss


def _doc(path: str) -> SimpleDocTemplate:
    return SimpleDocTemplate(
        path, pagesize=T.PAGE,
        leftMargin=T.MARGIN, rightMargin=T.MARGIN,
        topMargin=T.MARGIN, bottomMargin=T.MARGIN,
        title="LoL Deep Player Report", author="deep_report.py",
    )


# ══════════════════════════════════════════════════════════════════════════════
# TABLE HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def _table(data, col_widths=None, header_bg=None, row_bgs=None, fontsize=9) -> Table:
    t = Table(data, colWidths=col_widths, hAlign="LEFT")
    hbg = header_bg or T.NAVY
    rbgs = row_bgs or [T.WHITE, T.LIGHTER]
    ts = TableStyle([
        ("BACKGROUND",   (0, 0), (-1,  0), hbg),
        ("TEXTCOLOR",    (0, 0), (-1,  0), T.WHITE),
        ("FONTNAME",     (0, 0), (-1,  0), "Helvetica-Bold"),
        ("FONTSIZE",     (0, 0), (-1,  0), fontsize),
        ("ALIGN",        (0, 0), (-1,  0), "LEFT"),
        ("LINEBELOW",    (0, 0), (-1,  0), 0.5, T.BORDER),
        ("FONTSIZE",     (0, 1), (-1, -1), fontsize),
        ("VALIGN",       (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS",(0,1), (-1, -1), rbgs),
        ("GRID",         (0, 0), (-1, -1), 0.25, T.BORDER),
        ("LEFTPADDING",  (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING",   (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 4),
    ])
    t.setStyle(ts)
    return t


def _grade_table(data, col_widths=None) -> Table:
    """Report-card table with per-row grade colour coding."""
    t = Table(data, colWidths=col_widths, hAlign="LEFT")
    cmds = [
        ("BACKGROUND",   (0, 0), (-1, 0),  T.NAVY),
        ("TEXTCOLOR",    (0, 0), (-1, 0),  T.WHITE),
        ("FONTNAME",     (0, 0), (-1, 0),  "Helvetica-Bold"),
        ("FONTSIZE",     (0, 0), (-1, -1), 9),
        ("VALIGN",       (0, 0), (-1, -1), "TOP"),
        ("GRID",         (0, 0), (-1, -1), 0.25, T.BORDER),
        ("LEFTPADDING",  (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING",   (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 4),
        ("ALIGN",        (1, 0), (3, -1),  "CENTER"),
    ]
    for i, row in enumerate(data[1:], start=1):
        grade = str(row[2]) if len(row) > 2 else ""
        if grade.startswith("A"):
            bg = T.GRADE_A
        elif grade.startswith("B"):
            bg = T.GRADE_B
        elif grade.startswith("C"):
            bg = T.GRADE_C
        elif grade.startswith("D"):
            bg = T.GRADE_D
        else:
            bg = T.GRADE_F
        cmds.append(("BACKGROUND", (0, i), (-1, i), bg))
    t.setStyle(TableStyle(cmds))
    return t


def _hr(story, color=None):
    story.append(Spacer(1, 0.04 * inch))
    story.append(HRFlowable(width="100%", thickness=0.5, color=color or T.BORDER))
    story.append(Spacer(1, 0.04 * inch))


def _section(story, ss, title: str, subtitle: str = ""):
    story.append(Spacer(1, 0.14 * inch))
    story.append(Paragraph(title, ss["H2"]))
    if subtitle:
        story.append(Paragraph(subtitle, ss["Small"]))
    _hr(story, T.BORDER)


def _bullet(story, ss, items: List[str]):
    for item in items:
        story.append(Paragraph(f"• {item}", ss["Body"]))


def _kpi_row(story, ss, pairs: List[Tuple[str, str]], ncols: int = 4):
    """Compact KPI banner – label/value pairs in a coloured table."""
    rows = []
    chunk = []
    for p in pairs:
        chunk.append(p)
        if len(chunk) == ncols:
            rows.append(chunk)
            chunk = []
    if chunk:
        while len(chunk) < ncols:
            chunk.append(("", ""))
        rows.append(chunk)

    w = T.BODY_W / ncols
    for row in rows:
        cells = []
        for label, val in row:
            cells.append(
                Paragraph(f"<font size='8' color='#94A3B8'>{label}</font><br/>"
                          f"<font size='13' color='#1E2D40'><b>{val}</b></font>", ss["Body"])
            )
        t = Table([cells], colWidths=[w] * ncols, hAlign="LEFT")
        t.setStyle(TableStyle([
            ("BACKGROUND",   (0, 0), (-1, -1), T.LIGHTER),
            ("BOX",          (0, 0), (-1, -1), 0.5, T.BORDER),
            ("INNERGRID",    (0, 0), (-1, -1), 0.25, T.BORDER),
            ("LEFTPADDING",  (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING",   (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING",(0, 0), (-1, -1), 6),
            ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
        ]))
        story.append(t)
        story.append(Spacer(1, 0.04 * inch))


def _img(path: str, width: float = None) -> Image:
    w = width or T.BODY_W
    img = Image(path)
    img.drawWidth = w
    img.drawHeight = img.imageHeight * (w / img.imageWidth)
    return img


# ══════════════════════════════════════════════════════════════════════════════
# GRADING SYSTEM
# ══════════════════════════════════════════════════════════════════════════════

GRADE_SCALE = [
    (93, "A+"), (87, "A"), (80, "A−"),
    (73, "B+"), (67, "B"), (60, "B−"),
    (53, "C+"), (47, "C"), (40, "C−"),
    (33, "D+"), (27, "D"), (20, "D−"),
    (0,  "F"),
]

def _grade(score: Optional[float]) -> str:
    if score is None:
        return "—"
    for threshold, letter in GRADE_SCALE:
        if score >= threshold:
            return letter
    return "F"


def _score_metric(value: float, baseline: float, std: float, higher_is_better=True) -> float:
    """Map a metric to a 0-100 score anchored so baseline=50."""
    if std == 0 or std is None:
        return 50.0
    z = (value - baseline) / std
    if not higher_is_better:
        z = -z
    # Scale: ±2 std → ±40 points around 50
    return max(0.0, min(100.0, 50.0 + z * 20.0))


# ══════════════════════════════════════════════════════════════════════════════
# DATA HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def _g(d: Any, *path, default=None):
    """Safe deep-get."""
    cur = d
    for k in path:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(k, default)
        if cur is None:
            return default
    return cur


def _pct(x, decimals=1) -> str:
    try:
        return f"{float(x)*100:.{decimals}f}%"
    except Exception:
        return "—"


def _fmt(x, decimals=1) -> str:
    if x is None:
        return "—"
    try:
        f = float(x)
        if math.isnan(f):
            return "—"
        if decimals == 0 or f == int(f):
            return str(int(round(f)))
        return f"{f:.{decimals}f}"
    except Exception:
        return str(x) if str(x).strip() else "—"


def _delta(x, baseline, unit="", higher_is_better=True) -> str:
    try:
        diff = float(x) - float(baseline)
        sign = "+" if diff >= 0 else ""
        arrow = ("▲" if diff >= 0 else "▼") if higher_is_better else ("▼" if diff >= 0 else "▲")
        return f"{arrow} {sign}{diff:.1f}{unit}"
    except Exception:
        return "—"


def _item_name(item_id, legend: dict) -> str:
    return legend.get(str(item_id), str(item_id))


def _rune_name(rune_id, legend: dict) -> str:
    return legend.get(str(rune_id), str(rune_id))


def _role_label(role: str) -> str:
    return {
        "JUNGLE": "Jungle", "TOP": "Top", "MIDDLE": "Mid",
        "BOTTOM": "Bot / ADC", "UTILITY": "Support",
    }.get(str(role).upper(), role.title())


def _wrap(s: str, n: int = 90) -> str:
    if not s or len(s) <= n:
        return s
    words = s.split()
    lines, cur = [], []
    for w in words:
        cur.append(w)
        if len(" ".join(cur)) >= n:
            lines.append(" ".join(cur))
            cur = []
    if cur:
        lines.append(" ".join(cur))
    return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════════
# DATA LOADING
# ══════════════════════════════════════════════════════════════════════════════

def load_json(path: Path) -> Any:
    raw = path.read_bytes()
    if raw[:3] == b"\xef\xbb\xbf":
        raw = raw[3:]
    return json.loads(raw.decode("utf-8", errors="replace"))


def load_legend(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return load_json(path)
    except Exception:
        return {}


def load_per_game_rows(data: dict, focus_puuid: str) -> List[dict]:
    """Extract one dict per game for the focus player from raw processed_data."""
    rows = []
    for match_id, match in data.items():
        info = _g(match, "match_info", "info") or {}
        participants = info.get("participants") or []
        duration_s = _g(info, "gameDuration") or _g(info, "gameLength") or 0
        game_creation = _g(info, "gameCreation") or 0
        game_version = _g(info, "gameVersion") or ""

        for p in participants:
            puuid = p.get("puuid") or ""
            if puuid != focus_puuid:
                continue
            row = dict(p)
            row["_match_id"] = match_id
            row["_duration_s"] = float(duration_s)
            row["_game_creation"] = int(game_creation)
            row["_game_version"] = game_version
            chal = p.get("challenges") or {}
            row["_kp"] = chal.get("killParticipation") or 0.0
            row["_dmg_per_gold"] = chal.get("damagePerGold") or (
                (p.get("totalDamageDealtToChampions") or 0) / max(p.get("goldEarned") or 1, 1)
            )
            team_id = p.get("teamId") or 100
            team_kills = sum(
                q.get("kills", 0) for q in participants if q.get("teamId") == team_id
            )
            row["_team_kills"] = team_kills
            row["_kp_computed"] = (
                ((p.get("kills", 0) + p.get("assists", 0)) / max(team_kills, 1))
                if team_kills else 0.0
            )
            teams_info = info.get("teams") or []
            team_side = "BLUE" if team_id == 100 else "RED"
            row["_side"] = team_side
            for t in teams_info:
                if t.get("teamId") == team_id:
                    row["_team_won"] = t.get("win", False)
            rows.append(row)
            break

    rows.sort(key=lambda r: r.get("_game_creation", 0))
    return rows


# ══════════════════════════════════════════════════════════════════════════════
# CHART BUILDERS
# ══════════════════════════════════════════════════════════════════════════════

def _chart_radar(scores: Dict[str, float], labels: Dict[str, str], title: str, path: str):
    cats = list(scores.keys())
    vals = [max(0, min(100, scores[c])) for c in cats]
    vals += vals[:1]

    angles = np.linspace(0, 2 * np.pi, len(cats), endpoint=False).tolist()
    angles += angles[:1]

    fig, ax = plt.subplots(figsize=(5, 5), subplot_kw=dict(polar=True))
    ax.set_facecolor("#F8FAFC")
    fig.patch.set_facecolor("#F8FAFC")

    ax.plot(angles, vals, color="#2563EB", linewidth=2)
    ax.fill(angles, vals, color="#2563EB", alpha=0.20)

    # Reference rings
    for r in [25, 50, 75, 100]:
        ax.plot(angles, [r] * len(angles), color="#CBD5E1", linewidth=0.5, linestyle="--")

    ax.set_xticks(angles[:-1])
    ax.set_xticklabels([labels.get(c, c) for c in cats], size=8.5, color="#1E2D40")
    ax.set_yticks([25, 50, 75, 100])
    ax.set_yticklabels(["25", "50", "75", "100"], size=6.5, color="#94A3B8")
    ax.set_ylim(0, 100)
    ax.set_title(title, size=10, color="#1E2D40", pad=15, weight="bold")
    ax.spines["polar"].set_visible(False)

    plt.tight_layout()
    plt.savefig(path, dpi=130, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)


def _chart_line(series: Dict[str, List], title: str, ylabel: str, path: str, colors_=None):
    fig, ax = plt.subplots(figsize=(8, 2.6))
    ax.set_facecolor("#F8FAFC")
    fig.patch.set_facecolor("#F8FAFC")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["bottom"].set_color("#CBD5E1")
    ax.tick_params(colors="#475569", labelsize=8)
    ax.yaxis.label.set_color("#475569")
    ax.xaxis.label.set_color("#475569")

    palette = colors_ or T.CHART_COLORS
    for i, (label, vals) in enumerate(series.items()):
        xs = list(range(1, len(vals) + 1))
        ys = [v for v in vals]
        col = palette[i % len(palette)]
        ax.plot(xs, ys, marker="o", markersize=4, linewidth=1.8, color=col, label=label)

    ax.set_title(title, fontsize=9.5, color="#1E2D40", weight="bold", pad=6)
    ax.set_ylabel(ylabel, fontsize=8)
    ax.set_xlabel("Window (5 games each)", fontsize=8)
    if len(series) > 1:
        ax.legend(fontsize=7.5, framealpha=0.7)

    plt.tight_layout()
    plt.savefig(path, dpi=130, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)


def _chart_bar(labels: List[str], values: List[float], title: str, path: str,
               colors_=None, xlabel="", ylabel=""):
    fig, ax = plt.subplots(figsize=(8, max(2.2, len(labels) * 0.35 + 0.8)))
    ax.set_facecolor("#F8FAFC")
    fig.patch.set_facecolor("#F8FAFC")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["bottom"].set_color("#CBD5E1")
    ax.tick_params(colors="#475569", labelsize=8)

    palette = colors_ or ["#2563EB"] * len(labels)
    bars = ax.barh(labels, values, color=palette, height=0.55)
    for bar, val in zip(bars, values):
        ax.text(bar.get_width() + max(values) * 0.01, bar.get_y() + bar.get_height() / 2,
                f"{val:.1f}", va="center", ha="left", fontsize=7.5, color="#475569")

    ax.set_title(title, fontsize=9.5, color="#1E2D40", weight="bold", pad=6)
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=8)
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=8)
    ax.invert_yaxis()
    plt.tight_layout()
    plt.savefig(path, dpi=130, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)


def _chart_scatter_kda(rows: List[dict], path: str):
    """KDA vs game outcome scatter – one dot per game."""
    wins_kda, wins_cs, loss_kda, loss_cs = [], [], [], []
    for r in rows:
        k = r.get("kills", 0) or 0
        d = r.get("deaths", 0) or 0
        a = r.get("assists", 0) or 0
        kda = (k + a) / max(d, 1)
        cs = (r.get("totalMinionsKilled", 0) or 0)
        dur = r.get("_duration_s", 1800) or 1800
        cs_pm = cs / (dur / 60)
        if r.get("_team_won"):
            wins_kda.append(kda)
            wins_cs.append(cs_pm)
        else:
            loss_kda.append(kda)
            loss_cs.append(cs_pm)

    fig, ax = plt.subplots(figsize=(7, 3.5))
    ax.set_facecolor("#F8FAFC")
    fig.patch.set_facecolor("#F8FAFC")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.scatter(wins_cs,  wins_kda,  alpha=0.65, s=22, color="#10B981", label="Win",  zorder=3)
    ax.scatter(loss_cs,  loss_kda,  alpha=0.65, s=22, color="#EF4444", label="Loss", zorder=3)
    ax.axhline(y=sum(wins_kda + loss_kda) / max(len(wins_kda + loss_kda), 1),
               color="#F59E0B", linewidth=1, linestyle="--", label="Avg KDA")
    ax.set_xlabel("CS / min", fontsize=8, color="#475569")
    ax.set_ylabel("KDA", fontsize=8, color="#475569")
    ax.set_title("KDA vs CS/min  (green = win, red = loss)", fontsize=9.5, color="#1E2D40", weight="bold")
    ax.legend(fontsize=7.5, framealpha=0.7)
    ax.tick_params(labelsize=7.5, colors="#475569")
    plt.tight_layout()
    plt.savefig(path, dpi=130, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)


# ══════════════════════════════════════════════════════════════════════════════
# NARRATIVE ENGINE
# ══════════════════════════════════════════════════════════════════════════════

class Narrative:
    """Generates role-aware contextual sentences from analytics data."""

    def __init__(self, art: dict, role: str, legend: dict):
        self.a = art
        self.role = role.upper()
        self.leg = legend
        self.focus = art.get("focus") or {}
        self.delta = art.get("focus_vs_role_delta") or {}
        self.dist = _g(art, "distributions", "metrics") or {}
        self.early = art.get("early_game_tempo") or {}
        self.obj = art.get("objective_layer") or {}
        self.fight = art.get("fight_presence_quality") or {}
        self.summary = art.get("summary") or {}
        self.tags = art.get("focus_player_tags") or []

    # ── Overall narrative ─────────────────────────────────────────────────────

    def executive_summary(self) -> List[str]:
        paras = []
        games = self.summary.get("games", 0)
        wr = self.summary.get("winrate", 0)
        role_lbl = _role_label(self.role)
        champs = self.focus.get("top_champions") or []
        champ1 = champs[0][0] if champs else "Unknown"
        champ1_games = champs[0][1] if champs else 0
        champ2 = champs[1][0] if len(champs) > 1 else None

        champ_str = f"{champ1} ({champ1_games}g)"
        if champ2:
            champ2_games = champs[1][1]
            champ_str += f" and {champ2} ({champ2_games}g)"

        wr_desc = "winning slightly more than losing" if 0.48 < wr < 0.54 else (
            "performing above expectations" if wr >= 0.54 else "struggling to close out games"
        )

        paras.append(
            f"Across {games} ranked games as {role_lbl}, this player is <b>{_pct(wr, 1)}</b> winrate — "
            f"{wr_desc}. The champion pool is built around {champ_str}, "
            f"{'a narrow mastery-focused approach' if champ1_games / max(games,1) >= 0.50 else 'a moderately varied pool'}."
        )

        # KDA context
        kda = self.focus.get("kda", 0)
        kp = self.focus.get("kp", 0)
        deaths = self.focus.get("deaths", 0)
        kda_ctx = "strong" if kda >= 3.5 else ("solid" if kda >= 2.5 else "below average")
        paras.append(
            f"Combat output is <b>{kda_ctx}</b> at a <b>{_fmt(kda, 2)} KDA</b> "
            f"({_fmt(self.focus.get('kills',0), 1)}/{_fmt(deaths,1)}/{_fmt(self.focus.get('assists',0),1)} avg). "
            f"Kill participation sits at <b>{_pct(kp)}</b> of team kills, "
            f"{'indicating strong proactive presence' if kp >= 0.50 else 'suggesting missed opportunities to be part of team plays'}."
        )

        # Role-specific headline
        if self.role == "JUNGLE":
            jcs = _g(self.early, "avg", "jungle_cs_before_10") or 0
            crabs = _g(self.early, "avg", "initial_crab_count") or 0
            obj_edge = _g(self.obj, "objective_edge_avg", "dragons") or 0
            paras.append(
                f"As a jungler, early fundamentals show <b>{_fmt(jcs, 1)} jungle CS before minute 10</b> "
                f"and a <b>{_fmt(crabs, 2)} crab average</b> (first two scuttles). "
                f"Dragon control gives the team a <b>{'+' if obj_edge >= 0 else ''}{_fmt(obj_edge, 2)} dragon advantage</b> per game on average."
            )
        elif self.role == "TOP":
            cs = self.focus.get("cs", 0)
            gpm = self.focus.get("gpm", 0)
            paras.append(
                f"Laning efficiency: <b>{_fmt(cs, 0)} avg CS</b> total and <b>{_fmt(gpm, 0)} GPM</b>. "
                f"Solo-kill pressure in lane averages <b>{_fmt(_g(self.early, 'avg', 'solo_kills'), 1)}</b> per game."
            )
        elif self.role == "MIDDLE":
            paras.append(
                f"As a mid laner, roam-converted kill presence registers at <b>{_fmt(_g(self.early,'avg','solo_kills'),1)} solo kills</b> per game. "
                f"Gold income at <b>{_fmt(self.focus.get('gpm',0), 0)} GPM</b> "
                f"({'above' if self.delta.get('gpm',0) >= 0 else 'below'} the lane baseline)."
            )
        elif self.role == "BOTTOM":
            cs = self.focus.get("cs", 0)
            paras.append(
                f"As ADC, CS output is <b>{_fmt(cs, 0)} per game</b>. "
                f"Damage output at <b>{_fmt(self.focus.get('dpm',0), 0)} DPM</b> "
                f"({_delta(self.focus.get('dpm',0), self.focus.get('dpm',0)-self.delta.get('dpm',0), ' DPM')} vs lane peers)."
            )
        elif self.role == "UTILITY":
            vision = self.focus.get("vision", 0)
            paras.append(
                f"As support, the vision score average is <b>{_fmt(vision, 0)}</b> per game. "
                f"Ward placement at <b>{_fmt(self.focus.get('wardsPlaced',0), 1)}</b> wards/game "
                f"and control ward buying habits reflect map control priority."
            )

        # Strengths and weaknesses teaser
        strengths, weaknesses = self._derive_strengths_weaknesses()
        if strengths:
            paras.append(
                "<b>Key strengths:</b> " + "; ".join(strengths[:3]) + "."
            )
        if weaknesses:
            paras.append(
                "<b>Priority improvement areas:</b> " + "; ".join(weaknesses[:3]) + "."
            )

        return paras

    def _derive_strengths_weaknesses(self) -> Tuple[List[str], List[str]]:
        strengths, weaknesses = [], []
        delta = self.delta
        focus = self.focus

        if delta.get("kda", 0) >= 0.5:
            strengths.append("above-average KDA efficiency")
        if delta.get("dmg_to_objectives", 0) >= 1000:
            strengths.append("strong objective damage output")
        if delta.get("gpm", 0) >= 15:
            strengths.append("gold income above peers")
        if delta.get("kp", 0) >= 0.03:
            strengths.append("high kill participation")
        if delta.get("dpm", 0) >= 50:
            strengths.append("above-average damage per minute")

        if delta.get("vision", 0) <= -2:
            weaknesses.append(f"vision score {_delta(focus.get('vision',0), focus.get('vision',0)-delta.get('vision',0), '', False)} vs peers")
        if delta.get("dpm", 0) <= -50:
            weaknesses.append("damage output below lane baseline")
        if delta.get("dmg_per_gold", 0) <= -0.10:
            weaknesses.append("gold-to-damage conversion efficiency")
        if delta.get("kp", 0) <= -0.04:
            weaknesses.append("kill participation below lane average")
        if focus.get("deaths", 0) >= 7:
            weaknesses.append(f"high average deaths ({_fmt(focus.get('deaths',0), 1)}/game)")

        return strengths, weaknesses

    # ── Jungle-specific narrative ─────────────────────────────────────────────

    def jungle_pathing_narrative(self) -> List[str]:
        paras = []
        jcs = _g(self.early, "avg", "jungle_cs_before_10") or 0
        jcs_p50 = _g(self.early, "percentiles", "jungle_cs_before_10_p50") or 60
        jcs_p75 = _g(self.early, "percentiles", "jungle_cs_before_10_p75") or 68
        crabs = _g(self.early, "avg", "initial_crab_count") or 0

        jcs_desc = (
            "very efficient, suggesting a full-clear or near full-clear path"
            if jcs >= jcs_p75 else (
                "average, indicating a standard contested clear path" if jcs >= jcs_p50
                else "below average – early ganking is likely prioritised over farm, though this creates CS deficits if ganks don't convert"
            )
        )
        paras.append(
            f"Jungle CS before minute 10 averages <b>{_fmt(jcs, 1)}</b> (median for role: ~{_fmt(jcs_p50, 0)}, "
            f"top-quartile: ~{_fmt(jcs_p75, 0)}). This is <b>{jcs_desc}</b>."
        )

        crab_ctx = (
            "excellent scuttle priority – consistently securing vision and movement speed bonuses early"
            if crabs >= 1.6 else (
                "reasonable scuttle control, winning more first-scuttle duels than losing"
                if crabs >= 1.0 else "scuttle control is below average; contesting the first two crabs more consistently will improve early vision and river control"
            )
        )
        paras.append(f"Crab (scuttle) average of <b>{_fmt(crabs, 2)}/game</b> indicates {crab_ctx}.")

        solo_kills = _g(self.early, "avg", "solo_kills") or 0
        paras.append(
            f"Solo kills average <b>{_fmt(solo_kills, 2)}/game</b>. "
            f"{'This reflects aggressive, carry-oriented pathing where early skirmishes convert into advantages.' if solo_kills >= 1.5 else 'Solo kill conversion is modest, suggesting a more supportive gank-assist playstyle.'}"
        )
        return paras

    def fight_participation_narrative(self) -> List[str]:
        paras = []
        fq = self.fight
        tf_rate = fq.get("participation_rate_teamfights_avg") or 0
        fight_rate = fq.get("participation_rate_fights_avg") or 0
        late_tf = fq.get("late_arrival_rate_teamfights_avg") or 0
        late_f  = fq.get("late_arrival_rate_fights_avg") or 0

        tf_desc = (
            "dominant teamfight presence" if tf_rate >= 0.75
            else ("solid teamfight coverage" if tf_rate >= 0.60
                  else "below-average teamfight attendance — rotations to team fights need work")
        )
        paras.append(
            f"Teamfight participation rate: <b>{_pct(tf_rate)}</b> — <b>{tf_desc}</b>. "
            f"Late-arrival rate to teamfights is <b>{_pct(late_tf)}</b> "
            f"({'well-timed entrances' if late_tf <= 0.12 else 'arriving late to fights frequently – improve split-second decision-making on rotations'})."
        )

        fight_desc = (
            "proactive in small skirmishes" if fight_rate >= 0.25
            else ("present in skirmishes at average levels" if fight_rate >= 0.12
                  else "relatively absent from small skirmishes – likely prioritising farm or macro over duelling")
        )
        paras.append(
            f"Participation in smaller fights (non-teamfights): <b>{_pct(fight_rate)}</b> — {fight_desc}."
        )

        totals = fq.get("totals") or {}
        by_type = totals.get("participated_by_type") or {}
        paras.append(
            f"Total fight involvement over {self.summary.get('games',0)} games: "
            f"<b>{by_type.get('gank', 0)} ganks</b>, "
            f"<b>{by_type.get('teamfight', 0)} teamfights</b>, "
            f"<b>{by_type.get('fight', 0)} skirmishes</b>, "
            f"<b>{by_type.get('pick', 0)} picks</b>."
        )
        return paras

    def objective_narrative(self) -> List[str]:
        paras = []
        obj = self.obj
        team_dragons = _g(obj, "team_objectives_avg", "dragons") or 0
        enemy_dragons = _g(obj, "enemy_objectives_avg", "dragons") or 0
        dragon_edge = _g(obj, "objective_edge_avg", "dragons") or 0
        team_barons = _g(obj, "team_objectives_avg", "barons") or 0
        enemy_barons = _g(obj, "enemy_objectives_avg", "barons") or 0
        baron_edge = _g(obj, "objective_edge_avg", "barons") or 0
        steals_avg = _g(obj, "steals", "avg") or 0
        steal_rate = _g(obj, "steals", "games_with_steal_rate") or 0

        dragon_desc = (
            "strong dragon control, consistently converting early skirmish advantages into soul stack leads"
            if dragon_edge >= 0.5
            else ("neutral dragon control — roughly equal securing rate with opponents"
                  if abs(dragon_edge) < 0.3
                  else "below-average dragon control; this is a significant pattern to address")
        )
        paras.append(
            f"Dragon control: team secures <b>{_fmt(team_dragons, 2)}/game</b> vs enemy's "
            f"<b>{_fmt(enemy_dragons, 2)}/game</b> (edge: <b>{'+' if dragon_edge>=0 else ''}{_fmt(dragon_edge,2)}</b>). "
            f"This represents {dragon_desc}."
        )

        baron_desc = (
            "good Baron priority, converting mid-game power spikes into Baron buffs"
            if baron_edge >= 0.1
            else ("slight Baron deficit — games are often lost before Baron becomes decisive, or opponents are out-rotating"
                  if baron_edge < -0.05
                  else "even Baron securing rate")
        )
        paras.append(
            f"Baron control: team averages <b>{_fmt(team_barons, 2)}/game</b>, enemies <b>{_fmt(enemy_barons, 2)}/game</b> "
            f"(edge: <b>{'+' if baron_edge>=0 else ''}{_fmt(baron_edge,2)}</b>). {baron_desc.capitalize()}."
        )

        if steals_avg > 0 or steal_rate > 0:
            paras.append(
                f"Epic monster steals: <b>{_fmt(steals_avg, 2)}/game</b> average, occurring in <b>{_pct(steal_rate)}</b> of games. "
                f"{'A valuable desperation tool being leveraged well.' if steal_rate > 0.08 else 'Rare steal attempts suggest low-risk objective play.'}"
            )

        obj_dmg = self.focus.get("dmg_to_objectives", 0)
        obj_delta = self.delta.get("dmg_to_objectives", 0)
        paras.append(
            f"Objective damage contribution: <b>{_fmt(obj_dmg, 0)}/game</b> "
            f"({'+' if obj_delta >= 0 else ''}{_fmt(obj_delta, 0)} vs role peers). "
            f"{'This is a significant strength — structures and objectives are being targeted aggressively.' if obj_delta >= 1000 else ('At peer level.' if abs(obj_delta) < 500 else 'Below peer level; prioritise objective damage during sieges and objective fights.')}"
        )
        return paras

    def vision_narrative(self) -> List[str]:
        paras = []
        vision = self.focus.get("vision", 0)
        wards_placed = self.focus.get("wardsPlaced", 0)
        wards_killed = self.focus.get("wardsKilled", 0)
        vision_delta = self.delta.get("vision", 0)

        vision_desc = (
            "above-average vision investment"
            if vision_delta >= 2 else (
                "at the lane average"
                if abs(vision_delta) < 2
                else "below-average vision investment — a consistent liability"
            )
        )
        paras.append(
            f"Vision score averages <b>{_fmt(vision, 0)}/game</b> "
            f"({'+' if vision_delta>=0 else ''}{_fmt(vision_delta, 1)} vs role peers) — <b>{vision_desc}</b>."
        )
        paras.append(
            f"Ward placement: <b>{_fmt(wards_placed, 1)}/game</b>. "
            f"Enemy ward clears: <b>{_fmt(wards_killed, 1)}/game</b>. "
            f"{'Denying enemy vision actively is a strong habit.' if wards_killed >= 1.5 else 'Investing more in clearing enemy vision will improve map safety.'}"
        )

        if vision_delta <= -2:
            paras.append(
                "Vision deficit is a recurring pattern across the dataset. "
                "Prioritising control ward purchases, trinket swapping post-6, and dedicating 1-2 "
                "additional ward placements per game in contested river/jungle zones will compound into "
                "meaningful improvement in objective setup."
            )
        return paras

    def consistency_narrative(self) -> List[str]:
        paras = []
        bad_game_rate = _g(self.a, "distributions", "bad_game", "bad_game_rate") or 0
        avg_score = _g(self.a, "distributions", "bad_game", "avg_score") or 0
        score_dist = _g(self.a, "distributions", "bad_game", "score_distribution") or {}

        if bad_game_rate >= 0.60:
            consistency = "high inconsistency — a majority of games trigger multiple performance flags"
        elif bad_game_rate >= 0.40:
            consistency = "moderate inconsistency — roughly half of games fall below optimal thresholds"
        else:
            consistency = "reasonably consistent — most games stay within acceptable performance bands"

        paras.append(
            f"<b>Consistency analysis</b>: {_pct(bad_game_rate)} of games register as 'performance-flagged' "
            f"(2+ metrics below threshold simultaneously). Average flag score: <b>{_fmt(avg_score, 2)}</b>. "
            f"This indicates {consistency}."
        )

        deaths_dist = _g(self.a, "distributions", "metrics", "deaths") or {}
        deaths_std = deaths_dist.get("std") or 0
        if deaths_std >= 2.5:
            paras.append(
                f"Death variance is <b>high</b> (σ={_fmt(deaths_std, 2)}): game-to-game death counts swing dramatically. "
                "This is the hallmark of a feast-or-famine playstyle — either snowballing or getting demolished. "
                "Developing a consistent 'floor' on death prevention will stabilise results."
            )
        elif deaths_std >= 1.8:
            paras.append(
                f"Death counts show moderate variance (σ={_fmt(deaths_std, 2)}), typical of an aggressive player "
                "who can control risk when ahead but loses discipline when behind."
            )
        else:
            paras.append(
                f"Death variance is controlled (σ={_fmt(deaths_std, 2)}), suggesting a disciplined approach to "
                "positioning and risk management regardless of game state."
            )

        return paras


# ══════════════════════════════════════════════════════════════════════════════
# SCORECARD SECTION
# ══════════════════════════════════════════════════════════════════════════════

def _build_scorecard(art: dict, role: str, legend: dict) -> List[Tuple]:
    """Return list of (category, player_val_str, baseline_str, delta_str, score_float, grade_str, narrative_str)."""
    focus = art.get("focus") or {}
    delta = art.get("focus_vs_role_delta") or {}
    dist  = _g(art, "distributions", "metrics") or {}
    early = art.get("early_game_tempo") or {}
    fight = art.get("fight_presence_quality") or {}

    role_avgs = (art.get("role_averages_excluding_focus") or {}).get(role, {})
    baseline_gpm = role_avgs.get("gpm") or (focus.get("gpm", 0) - delta.get("gpm", 0))
    baseline_dpm = role_avgs.get("dpm") or (focus.get("dpm", 0) - delta.get("dpm", 0))
    baseline_vision = role_avgs.get("vision") or (focus.get("vision", 0) - delta.get("vision", 0))
    baseline_kda  = role_avgs.get("kda") or (focus.get("kda", 0) - delta.get("kda", 0))
    baseline_kp   = role_avgs.get("kp") or (focus.get("kp", 0) - delta.get("kp", 0))
    baseline_cs   = role_avgs.get("cs") or (focus.get("cs", 0) - delta.get("cs", 0))
    baseline_obj  = role_avgs.get("dmg_to_objectives") or (focus.get("dmg_to_objectives", 0) - delta.get("dmg_to_objectives", 0))
    baseline_dmg  = role_avgs.get("dpm") or (focus.get("dpm", 0) - delta.get("dpm", 0))
    baseline_dpg  = role_avgs.get("dmg_per_gold") or (focus.get("dmg_per_gold", 0) - delta.get("dmg_per_gold", 0))
    baseline_deaths = (role_avgs.get("deaths") or
                       (focus.get("deaths", 0) - (_g(dist, "deaths", "std") or 1) * 0))

    std_gpm    = _g(dist, "gpm",    "std") or 64
    std_dpm    = _g(dist, "dpm",    "std") or 277
    std_vision = _g(dist, "vision", "std") or 10
    std_kda    = _g(dist, "kda",    "std") or 4.2
    std_kp     = _g(dist, "kp",     "std") or 0.15
    std_cs     = _g(dist, "cs",     "std") or 53
    std_obj    = _g(dist, "dmg_to_objectives", "std") or 16000
    std_dpg    = _g(dist, "dmg_per_gold", "std") or 0.5
    std_deaths = _g(dist, "deaths", "std") or 3.8

    rows = []

    def row(cat, player_val, baseline, std, higher=True, unit="", dec=1, note=""):
        s = _score_metric(player_val, baseline, std, higher_is_better=higher)
        g = _grade(s)
        pv = _fmt(player_val, dec) + unit
        bv = _fmt(baseline, dec) + unit
        diff = player_val - baseline
        sign = "+" if diff >= 0 else ""
        arrow = ("▲" if diff >= 0 else "▼") if higher else ("▼" if diff >= 0 else "▲")
        dv = f"{arrow} {sign}{_fmt(diff, dec)}{unit}"
        rows.append((cat, pv, bv, dv, s, g, note))

    # KDA
    row("KDA (Kill/Death/Assist ratio)", focus.get("kda", 0), baseline_kda, std_kda,
        note="How many combined kills+assists per death; measures combat efficiency.")
    # Kill Participation
    row("Kill Participation", focus.get("kp", 0) * 100, baseline_kp * 100, std_kp * 100,
        unit="%", dec=1, note="% of team kills you participated in — measures map presence.")
    # Damage Per Minute
    row("Damage Per Minute (DPM)", focus.get("dpm", 0), baseline_dpm, std_dpm, unit="",
        note="Raw champion damage output normalised by game length.")
    # Gold Per Minute
    row("Gold Per Minute (GPM)", focus.get("gpm", 0), baseline_gpm, std_gpm,
        note="Economy efficiency — gold generation rate over the game.")
    # Objective Damage
    row("Objective Damage", focus.get("dmg_to_objectives", 0), baseline_obj, std_obj,
        note="Damage dealt to structures and objectives — siege contribution.")
    # Damage per Gold
    row("Gold → Damage Conversion", focus.get("dmg_per_gold", 0), baseline_dpg, std_dpg,
        note="How much damage you produce per gold spent — build efficiency.")
    # Vision Score
    row("Vision Score", focus.get("vision", 0), baseline_vision, std_vision,
        note="Ward placement, trinket usage and enemy ward clearing combined.")
    # CS (role-relevant label)
    cs_label = "Jungle CS" if role == "JUNGLE" else "Creep Score (CS)"
    row(cs_label, focus.get("cs", 0), baseline_cs, std_cs,
        dec=0, note="Farm total; for junglers includes both jungle camps and minions.")
    # Deaths (lower is better)
    row("Deaths (lower = better)", focus.get("deaths", 0), baseline_deaths, std_deaths,
        higher=False, dec=1, note="Average deaths per game; high deaths compound gold/time deficits.")

    # Role-specific extras
    if role == "JUNGLE":
        jcs = _g(art, "early_game_tempo", "avg", "jungle_cs_before_10") or 0
        jcs_p50 = _g(art, "early_game_tempo", "percentiles", "jungle_cs_before_10_p50") or 60
        s = _score_metric(jcs, jcs_p50, 8.0)
        rows.append(("Jungle CS Before 10 min", _fmt(jcs, 1), _fmt(jcs_p50, 1), "", s, _grade(s),
                     "Camp clear efficiency in the early game; higher = more efficient pathing."))
        tf_rate = fight.get("participation_rate_teamfights_avg") or 0
        s2 = _score_metric(tf_rate * 100, 65, 15)
        rows.append(("Teamfight Participation Rate", _pct(tf_rate), "~65%", "", s2, _grade(s2),
                     "How often you are present in teamfights when they occur."))

    return rows


# ══════════════════════════════════════════════════════════════════════════════
# REPORT SECTIONS
# ══════════════════════════════════════════════════════════════════════════════

def _sec_cover(story, ss, art: dict, player_name: str):
    """Full-width cover with player info."""
    summary = art.get("summary") or {}
    role = summary.get("focus_role") or "JUNGLE"
    games = summary.get("games") or 0
    wr = summary.get("winrate") or 0
    focus = art.get("focus") or {}
    champs = focus.get("top_champions") or []
    tags_raw = art.get("focus_player_tags") or []

    # Cover block using a coloured table as background
    cover_data = [[
        Paragraph(f"<font color='white'><b>{player_name}</b></font>", ss["Cover"]),
    ]]
    ct = Table(cover_data, colWidths=[T.BODY_W])
    ct.setStyle(TableStyle([
        ("BACKGROUND",   (0, 0), (-1, -1), T.NAVY),
        ("TOPPADDING",   (0, 0), (-1, -1), 24),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 10),
        ("LEFTPADDING",  (0, 0), (-1, -1), 20),
        ("RIGHTPADDING", (0, 0), (-1, -1), 20),
    ]))
    story.append(ct)
    story.append(Spacer(1, 0.06 * inch))

    sub_data = [[
        Paragraph(f"<font color='white'>{_role_label(role)} &nbsp;·&nbsp; {games} Ranked Games &nbsp;·&nbsp; {_pct(wr, 1)} WR</font>", ss["CoverSub"]),
    ]]
    st = Table(sub_data, colWidths=[T.BODY_W])
    st.setStyle(TableStyle([
        ("BACKGROUND",   (0, 0), (-1, -1), T.BLUE),
        ("TOPPADDING",   (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 8),
        ("LEFTPADDING",  (0, 0), (-1, -1), 20),
    ]))
    story.append(st)
    story.append(Spacer(1, 0.15 * inch))

    # Quick stat KPIs
    focus = art.get("focus") or {}
    k = focus.get("kills", 0)
    d = focus.get("deaths", 0)
    a = focus.get("assists", 0)
    _kpi_row(story, ss, [
        ("Avg K/D/A",   f"{_fmt(k,1)} / {_fmt(d,1)} / {_fmt(a,1)}"),
        ("KDA",         _fmt(focus.get("kda", 0), 2)),
        ("Kill Participation", _pct(focus.get("kp", 0))),
        ("Avg CS",      _fmt(focus.get("cs", 0), 0)),
    ])
    _kpi_row(story, ss, [
        ("GPM",         _fmt(focus.get("gpm", 0), 0)),
        ("DPM",         _fmt(focus.get("dpm", 0), 0)),
        ("Vision Score",_fmt(focus.get("vision", 0), 0)),
        ("Obj Damage",  _fmt(focus.get("dmg_to_objectives", 0), 0)),
    ])

    # Top champs
    if champs:
        story.append(Spacer(1, 0.08 * inch))
        story.append(Paragraph("Champion Pool", ss["H3"]))
        champ_data = [["Champion", "Games", "Win %", "Avg KDA", "Avg CS", "Avg GPM", "Avg DPM"]]
        cbd = art.get("focus_champion_breakdown") or []
        cbd_map = {c["champion"]: c for c in cbd if isinstance(c, dict)}
        for champ, cnt in champs[:8]:
            cb = cbd_map.get(champ, {})
            m = cb.get("avg_metrics") or {}
            wr_c = cb.get("winrate")
            champ_data.append([
                champ, str(cnt),
                _pct(wr_c) if wr_c is not None else "—",
                _fmt(m.get("kda"), 2),
                _fmt(m.get("cs"), 0),
                _fmt(m.get("gpm"), 0),
                _fmt(m.get("dpm"), 0),
            ])
        cw = [1.3*inch, 0.65*inch, 0.65*inch, 0.65*inch, 0.65*inch, 0.65*inch, 0.65*inch]
        story.append(_table(champ_data, col_widths=cw))

    # Tags
    if tags_raw:
        story.append(Spacer(1, 0.10 * inch))
        story.append(Paragraph("Player Identity Tags", ss["H3"]))
        tag_data = [["Tag", "Confidence", "Evidence"]]
        for t in tags_raw:
            ev = t.get("evidence") or []
            ev_str = "; ".join(ev) if isinstance(ev, list) else str(ev)
            tag_data.append([
                t.get("tag", "—").replace("_", " ").title(),
                _pct(t.get("confidence")),
                ev_str[:120],
            ])
        story.append(_table(tag_data, col_widths=[1.8*inch, 0.9*inch, T.BODY_W - 2.7*inch]))

    story.append(Spacer(1, 0.08 * inch))
    story.append(Paragraph(
        f"<font size='7.5' color='#94A3B8'>Generated {datetime.now().strftime('%Y-%m-%d')} · "
        f"deep_report.py</font>", ss["Caption"]
    ))


def _sec_executive(story, ss, narr: Narrative):
    _section(story, ss, "Executive Summary",
             "Role-contextual narrative overview of the player's strengths, weaknesses and playstyle tendencies.")
    for p in narr.executive_summary():
        story.append(Paragraph(p, ss["Body"]))
        story.append(Spacer(1, 0.05 * inch))


def _sec_scorecard(story, ss, art: dict, role: str, legend: dict):
    _section(story, ss, "Performance Scorecard",
             "All key metrics scored against role peers. Anchor: 50 = C (peer average).")
    rows = _build_scorecard(art, role, legend)
    data = [["Metric", "You", "Peers", "Delta", "Score", "Grade", "What This Measures"]]
    for cat, pv, bv, dv, score, grade, note in rows:
        data.append([cat, pv, bv, dv, _fmt(score, 0), grade, _wrap(note, 70)])
    cw = [1.85*inch, 0.65*inch, 0.65*inch, 0.70*inch, 0.50*inch, 0.50*inch, T.BODY_W - 4.85*inch]
    story.append(_grade_table(data, col_widths=cw))
    story.append(Spacer(1, 0.06 * inch))
    story.append(Paragraph(
        "<b>Grading:</b> A (80–100) · B (60–79) · C (40–59) · D (20–39) · F (0–19). "
        "Score 50 = exactly at role average. Std-deviation from role peers determines grade.",
        ss["Small"]
    ))


def _sec_role_analysis(story, ss, art: dict, role: str, narr: Narrative, tmpdir: Path):
    role_label = _role_label(role)
    _section(story, ss, f"{role_label} Role Analysis",
             f"Deep dive into metrics that matter most for the {role_label} position.")

    if role == "JUNGLE":
        story.append(Paragraph("<b>Early Game Pathing &amp; Clear Efficiency</b>", ss["H3"]))
        for p in narr.jungle_pathing_narrative():
            story.append(Paragraph(p, ss["Body"]))
        story.append(Spacer(1, 0.06 * inch))

        # Early game table
        early = art.get("early_game_tempo") or {}
        avg_eg = early.get("avg") or {}
        pct_eg = early.get("percentiles") or {}
        eg_data = [["Early Metric", "Avg (This Player)", "p50 (Peers)", "p75 (Peers)"]]
        for label, key, pk50, pk75 in [
            ("Jungle CS before min 10",   "jungle_cs_before_10", "jungle_cs_before_10_p50", "jungle_cs_before_10_p75"),
            ("Scuttles Secured (first 2)","initial_crab_count",  None, None),
            ("Solo Kills",                "solo_kills",           None, None),
        ]:
            val = avg_eg.get(key, "—")
            p50 = pct_eg.get(pk50, "—") if pk50 else "—"
            p75 = pct_eg.get(pk75, "—") if pk75 else "—"
            eg_data.append([label, _fmt(val, 2), _fmt(p50, 1) if p50 != "—" else "—", _fmt(p75, 1) if p75 != "—" else "—"])
        story.append(_table(eg_data, col_widths=[2.2*inch, 1.3*inch, 1.3*inch, 1.3*inch]))
        story.append(Spacer(1, 0.10 * inch))

        story.append(Paragraph("<b>Fight Presence &amp; Map Activity</b>", ss["H3"]))
        for p in narr.fight_participation_narrative():
            story.append(Paragraph(p, ss["Body"]))
        story.append(Spacer(1, 0.06 * inch))

        # Fight table
        fq = art.get("fight_presence_quality") or {}
        totals = (fq.get("totals") or {})
        by_type_total = totals.get("clusters_by_type") or {}
        participated = totals.get("participated_by_type") or {}
        fight_data = [["Fight Type", "Total in Games", "Participated", "Participation %", "Late Arrival %"]]
        for ft, late_key, part_key in [
            ("Teamfight", "late_arrival_rate_teamfights_avg", "participation_rate_teamfights_avg"),
            ("Gank",      "late_arrival_rate_fights_avg",     "participation_rate_fights_avg"),
            ("Skirmish (fight)", None, None),
            ("Pick",      None, None),
        ]:
            key = ft.lower().replace(" (fight)", "").replace("skirmish ", "fight")
            tot = by_type_total.get(key, by_type_total.get(ft.lower(), "—"))
            par = participated.get(key, participated.get(ft.lower(), "—"))
            games = fq.get(f"avg_clusters_per_game_by_type", {}).get(key, "—")
            prate = fq.get(part_key) if part_key else "—"
            lrate = fq.get(late_key) if late_key else "—"
            fight_data.append([
                ft,
                f"{_fmt(games, 2)}/game ({tot} total)" if tot != "—" else _fmt(games, 2),
                str(par) if par != "—" else "—",
                _pct(prate) if prate != "—" else "—",
                _pct(lrate) if lrate != "—" else "—",
            ])
        story.append(_table(fight_data, col_widths=[1.6*inch, 1.5*inch, 1.0*inch, 1.2*inch, 1.0*inch]))

    elif role in ("TOP", "MIDDLE"):
        story.append(Paragraph("<b>Laning &amp; Solo Play</b>", ss["H3"]))
        solo_kills = _g(art, "early_game_tempo", "avg", "solo_kills") or 0
        focus = art.get("focus") or {}
        story.append(Paragraph(
            f"Solo kills per game: <b>{_fmt(solo_kills, 2)}</b>. "
            f"CS average: <b>{_fmt(focus.get('cs', 0), 0)}</b>. "
            f"GPM: <b>{_fmt(focus.get('gpm', 0), 0)}</b>.",
            ss["Body"]
        ))
        for p in narr.fight_participation_narrative():
            story.append(Paragraph(p, ss["Body"]))

    elif role == "BOTTOM":
        story.append(Paragraph("<b>ADC Fundamentals</b>", ss["H3"]))
        focus = art.get("focus") or {}
        story.append(Paragraph(
            f"CS per game: <b>{_fmt(focus.get('cs', 0), 0)}</b>. "
            f"DPM: <b>{_fmt(focus.get('dpm', 0), 0)}</b>. "
            f"Gold per minute: <b>{_fmt(focus.get('gpm', 0), 0)}</b>. "
            f"Physical damage share: <b>{_pct((focus.get('phys_dmg_champs',0) or 0) / max(focus.get('dmg_to_champs',1) or 1, 1))}</b>.",
            ss["Body"]
        ))
        for p in narr.fight_participation_narrative():
            story.append(Paragraph(p, ss["Body"]))

    elif role == "UTILITY":
        story.append(Paragraph("<b>Support Fundamentals</b>", ss["H3"]))
        for p in narr.vision_narrative():
            story.append(Paragraph(p, ss["Body"]))
        for p in narr.fight_participation_narrative():
            story.append(Paragraph(p, ss["Body"]))


def _sec_objective(story, ss, art: dict, narr: Narrative):
    _section(story, ss, "Objective Control & Macro Impact",
             "Dragon, Baron, Herald and structure securing rates vs opponents.")
    for p in narr.objective_narrative():
        story.append(Paragraph(p, ss["Body"]))
        story.append(Spacer(1, 0.04 * inch))

    obj = art.get("objective_layer") or {}
    story.append(Spacer(1, 0.06 * inch))
    obj_data = [["Objective", "Team Avg/Game", "Enemy Avg/Game", "Edge (+) / Deficit (−)"]]
    team = obj.get("team_objectives_avg") or {}
    enemy = obj.get("enemy_objectives_avg") or {}
    edge = obj.get("objective_edge_avg") or {}
    for label, key in [("Dragons", "dragons"), ("Barons", "barons")]:
        tv = team.get(key, 0)
        ev = enemy.get(key, 0)
        eg = edge.get(key, 0)
        obj_data.append([
            label,
            _fmt(tv, 2),
            _fmt(ev, 2),
            f"{'+ ' if eg >= 0 else ''}{_fmt(eg, 2)} {'✓' if eg > 0 else '✗' if eg < -0.05 else '≈'}",
        ])

    steals = obj.get("steals") or {}
    obj_data.append(["Epic Monster Steals",
                     f"{_fmt(steals.get('avg', 0), 2)}/game",
                     f"{_pct(steals.get('games_with_steal_rate', 0))} of games",
                     "—"])

    earliest = obj.get("earliest") or {}
    obj_data.append(["Earliest Dragon (p50)", f"{_fmt((earliest.get('earliest_dragon_seconds_p50') or 0) / 60, 1)} min", "—", "—"])
    obj_data.append(["Earliest Baron (p50)",  f"{_fmt((earliest.get('earliest_baron_seconds_p50') or 0) / 60, 1)} min", "—", "—"])

    story.append(_table(obj_data, col_widths=[2.0*inch, 1.3*inch, 1.5*inch, 1.5*inch]))

    # Objective damage
    focus = art.get("focus") or {}
    delta = art.get("focus_vs_role_delta") or {}
    story.append(Spacer(1, 0.08 * inch))
    story.append(Paragraph(
        f"<b>Objective Damage (structures + objectives):</b> {_fmt(focus.get('dmg_to_objectives',0), 0)}/game "
        f"(delta vs peers: {'+' if delta.get('dmg_to_objectives',0) >= 0 else ''}{_fmt(delta.get('dmg_to_objectives',0), 0)}). "
        f"<b>Total Damage to Champions:</b> {_fmt(focus.get('dmg_to_champs',0), 0)}/game.",
        ss["Body"]
    ))


def _sec_champion_pool(story, ss, art: dict, legend: dict):
    _section(story, ss, "Champion Pool Deep Dive",
             "Per-champion performance breakdown. Minimum 3 games shown.")
    cbd = art.get("focus_champion_breakdown") or []
    if not cbd:
        story.append(Paragraph("No champion breakdown data.", ss["Body"]))
        return

    for cb in cbd:
        if not isinstance(cb, dict):
            continue
        champ = cb.get("champion", "Unknown")
        games = cb.get("games", 0)
        wr = cb.get("winrate")
        m = cb.get("avg_metrics") or {}

        # Champion header
        wr_colour = "#10B981" if (wr or 0) >= 0.52 else ("#EF4444" if (wr or 0) < 0.45 else "#F59E0B")
        story.append(KeepTogether([
            Paragraph(
                f"<font color='#1E2D40'><b>{champ}</b></font> "
                f"<font size='9' color='#475569'>— {games} games · "
                f"<font color='{wr_colour}'><b>{_pct(wr)}</b></font> WR</font>",
                ss["H3"]
            ),
        ]))

        # Metrics table
        metric_data = [["Metric", "Value", "Metric", "Value"]]
        pairs = [
            ("KDA",          _fmt(m.get("kda"), 2)),
            ("CS/game",      _fmt(m.get("cs"), 0)),
            ("Kill Part.",   _pct(m.get("kp"))),
            ("GPM",          _fmt(m.get("gpm"), 0)),
            ("DPM",          _fmt(m.get("dpm"), 0)),
            ("Obj Damage",   _fmt(m.get("dmg_to_objectives"), 0)),
            ("Avg Deaths",   _fmt(m.get("deaths"), 1)),
            ("Dmg/Gold",     _fmt(m.get("dmg_per_gold"), 2)),
        ]
        for i in range(0, len(pairs), 2):
            l1, v1 = pairs[i]
            l2, v2 = pairs[i + 1] if i + 1 < len(pairs) else ("", "")
            metric_data.append([l1, v1, l2, v2])
        cw = [1.4*inch, 0.9*inch, 1.4*inch, 0.9*inch]
        story.append(_table(metric_data, col_widths=cw, header_bg=T.GRAY))
        story.append(Spacer(1, 0.05 * inch))

        # Win signal items
        ws = cb.get("win_signal") or {}
        win_items = ws.get("items_more_common_in_wins") or []
        if win_items:
            item_names = [_item_name(iid, legend) for iid, _ in win_items[:5]]
            story.append(Paragraph(
                f"<b>Win-correlated items:</b> {', '.join(item_names)}",
                ss["Small"]
            ))

        # Top runes
        runes = cb.get("top_runes") or []
        if runes:
            rune_names = [_rune_name(rid, legend) for rid, _ in runes[:6]]
            story.append(Paragraph(
                f"<b>Top runes:</b> {', '.join(rune_names)}",
                ss["Small"]
            ))

        story.append(Spacer(1, 0.10 * inch))


def _sec_builds(story, ss, art: dict, legend: dict):
    _section(story, ss, "Build Analysis",
             "Most common item purchase sequences, core items and win-signal items.")

    focus = art.get("focus") or {}

    # Top end-game items frequency
    story.append(Paragraph("<b>Most Frequent Completed Items</b>", ss["H3"]))
    top_items = focus.get("top_items_end") or []
    if top_items:
        item_data = [["Item", "Games Built", "% of Games"]]
        games_total = (art.get("summary") or {}).get("games") or 1
        for iid, cnt in top_items[:20]:
            item_data.append([
                _item_name(iid, legend),
                str(cnt),
                _pct(cnt / games_total),
            ])
        story.append(_table(item_data, col_widths=[3.5*inch, 1.0*inch, 1.0*inch]))
    story.append(Spacer(1, 0.10 * inch))

    # Build orders
    story.append(Paragraph("<b>Top Build Order Sequences (first 8 items purchased)</b>", ss["H3"]))
    orders = art.get("focus_build_orders_top") or []
    if orders:
        build_data = [["Sequence", "Count", "WR"]]
        for o in orders[:10]:
            names = o.get("sequence_names") or [_item_name(i, legend) for i in (o.get("sequence_ids") or [])]
            seq = " → ".join(str(n) for n in names[:8])
            cnt = o.get("count", 0)
            wr = o.get("winrate")
            build_data.append([seq[:90], str(cnt), _pct(wr)])
        story.append(_table(build_data, col_widths=[T.BODY_W - 1.4*inch, 0.6*inch, 0.7*inch], fontsize=8))
    story.append(Spacer(1, 0.06 * inch))

    # Top runes
    story.append(Paragraph("<b>Most Frequent Runes</b>", ss["H3"]))
    top_runes = focus.get("top_runes") or []
    if top_runes:
        games_total = (art.get("summary") or {}).get("games") or 1
        rune_data = [["Rune", "Games Used", "% of Games"]]
        for rid, cnt in top_runes[:12]:
            rune_data.append([_rune_name(rid, legend), str(cnt), _pct(cnt / games_total)])
        story.append(_table(rune_data, col_widths=[3.5*inch, 1.0*inch, 1.0*inch]))


def _sec_vision(story, ss, art: dict, narr: Narrative):
    _section(story, ss, "Vision & Map Control",
             "Ward placement, ward clearing, and vision score analysis.")
    for p in narr.vision_narrative():
        story.append(Paragraph(p, ss["Body"]))
        story.append(Spacer(1, 0.04 * inch))

    focus = art.get("focus") or {}
    vis_data = [["Metric", "This Player", "Context"]]
    vis_data.append(["Vision Score (avg)", _fmt(focus.get("vision", 0), 0), "Higher = better map awareness contribution"])
    vis_data.append(["Wards Placed (avg)", _fmt(focus.get("wardsPlaced", 0), 1), "Ward placement frequency"])
    vis_data.append(["Wards Cleared (avg)", _fmt(focus.get("wardsKilled", 0), 1), "Actively denying enemy vision"])

    delta = art.get("focus_vs_role_delta") or {}
    vis_data.append([
        "Vision vs Peers (delta)",
        f"{'+' if delta.get('vision',0) >= 0 else ''}{_fmt(delta.get('vision',0), 1)}",
        "Positive = above role baseline, Negative = below"
    ])
    story.append(_table(vis_data, col_widths=[2.2*inch, 1.3*inch, T.BODY_W - 3.5*inch]))


def _sec_consistency(story, ss, art: dict, narr: Narrative, rows: List[dict]):
    _section(story, ss, "Consistency & Game-to-Game Variance",
             "How stable is performance? Variance analysis reveals feast-or-famine patterns.")
    for p in narr.consistency_narrative():
        story.append(Paragraph(p, ss["Body"]))
        story.append(Spacer(1, 0.04 * inch))

    dist = _g(art, "distributions", "metrics") or {}
    story.append(Paragraph("<b>Metric Distribution Summary</b>", ss["H3"]))
    dist_data = [["Metric", "Mean", "Std Dev", "p10", "p25", "p50", "p75", "p90"]]
    for mkey, mlabel in [
        ("kills", "Kills"), ("deaths", "Deaths"), ("assists", "Assists"),
        ("kda", "KDA"), ("kp", "KP"), ("cs", "CS"),
        ("gpm", "GPM"), ("dpm", "DPM"), ("vision", "Vision"),
        ("dmg_to_objectives", "Obj Dmg"),
    ]:
        d = dist.get(mkey) or {}
        pcts = d.get("percentiles") or {}
        val_is_pct = mkey == "kp"
        fmt_ = lambda v: _pct(v) if val_is_pct and v is not None else _fmt(v, 1)
        dist_data.append([
            mlabel,
            fmt_(d.get("mean")),
            fmt_(d.get("std")),
            fmt_(pcts.get("10")),
            fmt_(pcts.get("25")),
            fmt_(pcts.get("50")),
            fmt_(pcts.get("75")),
            fmt_(pcts.get("90")),
        ])
    cw_d = [0.85*inch] + [0.75*inch] * 7
    story.append(_table(dist_data, col_widths=cw_d))

    # Bad game breakdown
    story.append(Spacer(1, 0.10 * inch))
    story.append(Paragraph("<b>Performance Flag Distribution</b>", ss["H3"]))
    bad = _g(art, "distributions", "bad_game") or {}
    score_dist = bad.get("score_distribution") or {}
    thresholds = bad.get("thresholds") or {}
    story.append(Paragraph(
        f"Threshold definitions — "
        f"Deaths ≥ {thresholds.get('deaths_gte', 8)} · "
        f"CS/min &lt; {thresholds.get('cs_per_min_lt', 5.5)} · "
        f"KP &lt; {_pct(thresholds.get('kp_lt', 0.38))} · "
        f"GPM &lt; {thresholds.get('gpm_lt', 350)} · "
        f"DPM &lt; {thresholds.get('dpm_lt', 450)}. "
        f"A game is flagged if ≥2 thresholds fail simultaneously.",
        ss["Small"]
    ))
    story.append(Spacer(1, 0.04 * inch))
    flag_data = [["Flags Hit", "# Games", "% of Total", "Interpretation"]]
    interpretations = {
        "1": "One metric struggling — game was probably close to normal",
        "2": "Two metrics below par — a noticeably sub-par game",
        "3": "Three metrics below par — a rough game",
        "4": "Four metrics below par — performance breakdown",
        "5": "All five metrics below par — complete performance collapse",
    }
    for k in sorted(score_dist.keys(), key=int):
        cnt = score_dist[k]
        total = bad.get("games_total") or (art.get("summary") or {}).get("games") or 100
        flag_data.append([
            f"{k} flags",
            str(cnt),
            _pct(cnt / total),
            interpretations.get(k, "—"),
        ])
    story.append(_table(flag_data, col_widths=[0.8*inch, 0.7*inch, 0.8*inch, T.BODY_W - 2.3*inch]))


def _sec_matchups(story, ss, art: dict):
    _section(story, ss, "Ally Synergy & Enemy Matchups",
             "Winrates with specific teammates and against common enemy compositions.")
    ms = art.get("matchups_and_synergy") or {}

    # Enemy junglers (if role == JUNGLE)
    role = (art.get("summary") or {}).get("focus_role", "JUNGLE")
    if role == "JUNGLE":
        enemies = ms.get("enemy_junglers") or []
        if enemies:
            story.append(Paragraph("<b>vs Enemy Junglers</b>", ss["H3"]))
            story.append(Paragraph("Winrate when playing against specific enemy jungle picks (≥3 games shown).", ss["Small"]))
            enemy_data = [["Enemy Jungler", "Games", "WR", "Signal"]]
            for e in enemies:
                wr = e.get("winrate", 0)
                signal = "✓ Favourable" if wr >= 0.60 else ("✗ Unfavourable" if wr <= 0.40 else "≈ Even")
                enemy_data.append([e.get("champion", "?"), str(e.get("games", 0)), _pct(wr), signal])
            story.append(_table(enemy_data, col_widths=[1.5*inch, 0.7*inch, 0.8*inch, 1.2*inch]))
            story.append(Spacer(1, 0.10 * inch))

    # Ally synergy by lane
    ally = ms.get("ally_synergy_by_role") or {}
    if ally:
        story.append(Paragraph("<b>Ally Synergy by Lane</b>", ss["H3"]))
        story.append(Paragraph("Winrate when a specific champion is on your team in a given role (≥3 games).", ss["Small"]))
        story.append(Spacer(1, 0.04 * inch))

        for lane in ["TOP", "MIDDLE", "BOTTOM", "UTILITY"]:
            allies = ally.get(lane) or []
            if not allies:
                continue
            story.append(Paragraph(f"<b>{_role_label(lane)}</b>", ss["BodyBold"]))
            ally_data = [["Champion", "Games", "WR", "Signal"]]
            for a in allies:
                wr = a.get("winrate", 0)
                signal = "✓ Good synergy" if wr >= 0.60 else ("✗ Poor synergy" if wr <= 0.35 else "≈ Neutral")
                ally_data.append([a.get("champion", "?"), str(a.get("games", 0)), _pct(wr), signal])
            story.append(_table(ally_data, col_widths=[1.5*inch, 0.7*inch, 0.8*inch, 1.5*inch]))
            story.append(Spacer(1, 0.06 * inch))


def _extract_window_series(art: dict) -> Tuple[Dict[str, List], Dict[str, float]]:
    """Extract series dict {metric: [val, val, ...]} from rolling_windows structure."""
    rw = art.get("rolling_windows") or {}
    focus_role = (art.get("summary") or {}).get("focus_role", "JUNGLE")

    # Prefer the focus team's own role window
    positions = rw.get("positions") or {}
    role_key = f"FOCUS_TEAM_{focus_role}"
    pos_data = positions.get(role_key) or {}

    # Fallback: any FOCUS_TEAM position
    if not pos_data:
        for k, v in positions.items():
            if k.startswith("FOCUS_TEAM") and isinstance(v, dict) and v.get("windows"):
                pos_data = v
                break

    windows_list = pos_data.get("windows") or []
    trend = pos_data.get("trend_newest_minus_oldest") or rw.get("trend_newest_minus_oldest") or {}

    if not windows_list:
        return {}, trend

    # Build series from list of window dicts
    metric_keys = ["winrate", "kda", "kp", "cs", "gpm", "dpm", "vision", "dmg_to_objectives"]
    series: Dict[str, List] = {k: [] for k in metric_keys}
    for w in windows_list:
        avg = w.get("avg") or {}
        for k in metric_keys:
            val = avg.get(k)
            series[k].append(float(val) if val is not None else None)

    return series, trend


def _sec_trends(story, ss, art: dict, tmpdir: Path):
    _section(story, ss, "Performance Trends (Rolling Windows)",
             "Each data point = 5-game rolling average. Shows direction of improvement or decline.")

    series_data, trend_info = _extract_window_series(art)

    if not series_data or not any(series_data.values()):
        story.append(Paragraph("Insufficient data for rolling window analysis (need ≥20 games).", ss["Body"]))
        return

    # Build trend summary table
    trend_labels = {
        "winrate": "Win Rate", "kda": "KDA", "kp": "Kill Part.",
        "cs": "CS", "gpm": "GPM", "dpm": "DPM",
        "vision": "Vision", "dmg_to_objectives": "Obj Dmg",
    }
    trend_rows = []
    for key, label in trend_labels.items():
        vals = series_data.get(key)
        if not vals or len(vals) < 2:
            continue
        first = next((v for v in vals if v is not None), None)
        last  = next((v for v in reversed(vals) if v is not None), None)
        if first is None or last is None:
            continue
        change = last - first
        direction = "↑ Improving" if change > 0.02 * abs(first + 1e-9) else \
                    ("↓ Declining" if change < -0.02 * abs(first + 1e-9) else "→ Stable")
        trend_rows.append([label,
                           _fmt(first, 2) if key not in ("winrate","kp") else _pct(first),
                           _fmt(last, 2) if key not in ("winrate","kp") else _pct(last),
                           direction])

    if trend_rows:
        story.append(Paragraph("<b>Trend Summary: First Window → Last Window</b>", ss["H3"]))
        trend_table = [["Metric", "Earliest 5-game avg", "Latest 5-game avg", "Direction"]] + trend_rows
        story.append(_table(trend_table, col_widths=[1.5*inch, 1.5*inch, 1.5*inch, 1.5*inch]))
        story.append(Spacer(1, 0.10 * inch))

    # Generate line charts
    chart_groups = [
        ("Winrate Over Time", {"Win Rate": series_data.get("winrate")}, "Win Rate", ["#10B981"]),
        ("KDA Over Time", {"KDA": series_data.get("kda")}, "KDA", ["#2563EB"]),
        ("CS Over Time", {"CS": series_data.get("cs")}, "CS per game", ["#F59E0B"]),
        ("GPM / DPM Over Time", {
            "GPM": series_data.get("gpm"),
            "DPM": series_data.get("dpm"),
        }, "Per Minute", ["#8B5CF6", "#EF4444"]),
        ("Vision Score Over Time", {"Vision": series_data.get("vision")}, "Vision Score", ["#0EA5E9"]),
        ("Objective Damage Over Time", {"Obj Dmg": series_data.get("dmg_to_objectives")}, "Obj Damage", ["#F97316"]),
    ]

    for title, series_map, ylabel, pal in chart_groups:
        clean = {k: [v for v in vals if v is not None] for k, vals in series_map.items() if vals}
        if not any(clean.values()):
            continue
        chart_path = str(tmpdir / f"trend_{title.replace(' ', '_').lower()}.png")
        try:
            _chart_line(clean, title, ylabel, chart_path, colors_=pal)
            story.append(_img(chart_path, width=T.BODY_W))
            story.append(Spacer(1, 0.08 * inch))
        except Exception as e:
            story.append(Paragraph(f"[Chart error: {e}]", ss["Small"]))


def _sec_improvement(story, ss, art: dict, role: str):
    _section(story, ss, "Improvement Priorities",
             "Evidence-based ranking of the highest-leverage areas to focus on in practice.")

    delta = art.get("focus_vs_role_delta") or {}
    focus = art.get("focus") or {}
    bad = _g(art, "distributions", "bad_game") or {}
    tags = art.get("focus_player_tags") or []

    priorities = []

    # Analyse deficits and assign priority
    vision_d = delta.get("vision", 0)
    if vision_d <= -2:
        priorities.append({
            "area": "Vision Score",
            "gap": f"{_fmt(vision_d, 1)} below peers",
            "impact": "High",
            "actions": [
                "Swap trinket to Farsight Alteration post-level 9 for consistent deep vision.",
                "Buy at least 1–2 control wards per back.",
                "Place wards in baron/dragon pit before contesting objectives.",
            ]
        })

    dpm_d = delta.get("dpm", 0)
    if dpm_d <= -60:
        priorities.append({
            "area": "Damage Output (DPM)",
            "gap": f"{_fmt(dpm_d, 0)} below peers",
            "impact": "High",
            "actions": [
                "Review build path: ensure ability haste and AP/AD items are completed before 25 min.",
                "Track your position in teamfights — back-to-front positioning leads to lower damage output.",
                "Look at games where DPM is very low: are you clearing camps instead of fighting?",
            ]
        })

    dpg_d = delta.get("dmg_per_gold", 0)
    if dpg_d <= -0.10:
        priorities.append({
            "area": "Gold-to-Damage Efficiency",
            "gap": f"{_fmt(dpg_d, 2)} below peers",
            "impact": "Medium",
            "actions": [
                "Prioritise damage items over utility/tank items unless team composition requires it.",
                "Check if unspent gold is holding back your power spikes.",
                "Consider build adaptation to current game meta if item choices feel inconsistent.",
            ]
        })

    kp_d = delta.get("kp", 0)
    if kp_d <= -0.04:
        priorities.append({
            "area": "Kill Participation",
            "gap": f"{_pct(kp_d)} below peers",
            "impact": "Medium",
            "actions": [
                f"{'Increase gank frequency — look for lanes that are pushed under their tower.' if role == 'JUNGLE' else 'Make more proactive roaming decisions.'}",
                "Track your movement patterns: are you in position when team fights break out?",
                "Respond faster to ping notifications — missing fights by a few seconds adds up.",
            ]
        })

    deaths_avg = focus.get("deaths", 0)
    deaths_std = _g(art, "distributions", "metrics", "deaths", "std") or 0
    if deaths_avg >= 6.5 or deaths_std >= 2.5:
        priorities.append({
            "area": "Death Reduction",
            "gap": f"{_fmt(deaths_avg, 1)} deaths/game avg, σ={_fmt(deaths_std, 2)}",
            "impact": "High",
            "actions": [
                "Identify which specific scenarios cause most deaths (solo overextension, teamfight aggression, late-game positioning).",
                "When ahead, play for objectives rather than seeking kills — trading deaths for kills rarely scales.",
                "Ward aggressively when on the losing team — most avoidable deaths happen from unwarded flanks.",
            ]
        })

    bad_rate = bad.get("bad_game_rate") or 0
    if bad_rate >= 0.55:
        priorities.append({
            "area": "Game-to-Game Consistency",
            "gap": f"{_pct(bad_rate)} of games flag 2+ metrics below threshold",
            "impact": "High",
            "actions": [
                "Establish a pre-game mental checklist: CS target (e.g., 7+ CS/min), KP target (≥40%), and vision target.",
                "Review your worst-performing games: is there a consistent trigger (game state, champion, matchup)?",
                "Avoid tilt sessions — if you drop 2 games in a row, take a 15-min break before queuing again.",
            ]
        })

    if role == "JUNGLE":
        jcs = _g(art, "early_game_tempo", "avg", "jungle_cs_before_10") or 0
        jcs_p50 = _g(art, "early_game_tempo", "percentiles", "jungle_cs_before_10_p50") or 60
        if jcs < jcs_p50 - 5:
            priorities.append({
                "area": "Early Jungle Clear Efficiency",
                "gap": f"{_fmt(jcs, 1)} CS/10min (peers: {_fmt(jcs_p50, 0)})",
                "impact": "Medium",
                "actions": [
                    "Practice optimal camp-to-camp paths in practice tool to minimise walk time.",
                    "If ganking frequently pre-5, ensure camps are cleared on the way back — no wasted routes.",
                    "Red-Blue smite and level-2 camp prioritisation can get 4–6 extra camps by minute 10.",
                ]
            })

    # Add tag-based priorities
    for t in tags:
        tag_name = t.get("tag", "")
        if tag_name == "vision_deficient" and not any(p["area"] == "Vision Score" for p in priorities):
            priorities.append({
                "area": "Vision Score (Tag-flagged)",
                "gap": "Flagged as vision-deficient by player tag system",
                "impact": "High",
                "actions": ["See vision actions above."]
            })

    if not priorities:
        priorities.append({
            "area": "Sustain Current Performance",
            "gap": "No major deficits found",
            "impact": "Low",
            "actions": [
                "Focus on maintaining consistency across all current strengths.",
                "Begin tracking opponent patterns to find matchup-specific edges.",
            ]
        })

    # Render
    priorities.sort(key=lambda p: {"High": 0, "Medium": 1, "Low": 2}.get(p["impact"], 3))
    for i, pri in enumerate(priorities, 1):
        impact_colour = "#EF4444" if pri["impact"] == "High" else ("#F59E0B" if pri["impact"] == "Medium" else "#10B981")
        story.append(KeepTogether([
            Paragraph(
                f"<b>{i}. {pri['area']}</b>  "
                f"<font color='{impact_colour}'>● {pri['impact']} Impact</font>  "
                f"<font color='#94A3B8'>({pri['gap']})</font>",
                ss["BodyBold"]
            ),
            *[Paragraph(f"  — {a}", ss["Body"]) for a in pri["actions"]],
            Spacer(1, 0.06 * inch),
        ]))


def _sec_per_game_highlight(story, ss, rows: List[dict], art: dict, legend: dict, tmpdir: Path, max_games: int = 20):
    """Show the most notable recent games."""
    if not rows:
        return
    _section(story, ss, f"Recent Game Log (last {min(max_games, len(rows))} games)",
             "Individual game stats. Bolded rows indicate exceptional performances (top/bottom 10%).")

    recent = rows[-max_games:]

    game_data = [["#", "Champion", "W/L", "K/D/A", "KDA", "CS", "GPM", "DPM", "Vision", "Obj Dmg", "Min"]]
    for i, r in enumerate(recent, 1):
        k = r.get("kills", 0) or 0
        d = r.get("deaths", 0) or 0
        a = r.get("assists", 0) or 0
        kda = (k + a) / max(d, 1)
        dur  = r.get("_duration_s") or 1200
        dur_min = dur / 60
        cs = r.get("totalMinionsKilled", 0) or 0
        gold = r.get("goldEarned", 0) or 0
        dmg = r.get("totalDamageDealtToChampions", 0) or 0
        obj = r.get("damageDealtToObjectives", 0) or 0
        vis = r.get("visionScore", 0) or 0
        win = r.get("_team_won", False)
        gpm = gold / dur_min if dur_min > 0 else 0
        dpm = dmg / dur_min if dur_min > 0 else 0

        game_data.append([
            str(i),
            r.get("championName", "?"),
            "W" if win else "L",
            f"{k}/{d}/{a}",
            _fmt(kda, 2),
            str(cs),
            _fmt(gpm, 0),
            _fmt(dpm, 0),
            str(vis),
            _fmt(obj, 0),
            _fmt(dur_min, 0),
        ])

    cw = [0.22*inch, 0.9*inch, 0.28*inch, 0.72*inch, 0.45*inch,
          0.42*inch, 0.50*inch, 0.55*inch, 0.50*inch, 0.72*inch, 0.40*inch]

    t = Table(game_data, colWidths=cw, hAlign="LEFT")
    cmds = [
        ("BACKGROUND",    (0, 0), (-1, 0),  T.NAVY),
        ("TEXTCOLOR",     (0, 0), (-1, 0),  T.WHITE),
        ("FONTNAME",      (0, 0), (-1, 0),  "Helvetica-Bold"),
        ("FONTSIZE",      (0, 0), (-1, -1), 7.5),
        ("GRID",          (0, 0), (-1, -1), 0.25, T.BORDER),
        ("LEFTPADDING",   (0, 0), (-1, -1), 3),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 3),
        ("TOPPADDING",    (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN",         (2, 1), (2, -1),  "CENTER"),
    ]
    for i, r in enumerate(recent, 1):
        win = r.get("_team_won", False)
        bg = colors.HexColor("#DCFCE7") if win else colors.HexColor("#FEE2E2")
        cmds.append(("BACKGROUND", (2, i), (2, i), bg))
    t.setStyle(TableStyle(cmds))
    story.append(t)

    # Scatter plot
    if len(rows) >= 10:
        chart_path = str(tmpdir / "kda_cs_scatter.png")
        try:
            _chart_scatter_kda(rows, chart_path)
            story.append(Spacer(1, 0.10 * inch))
            story.append(_img(chart_path, width=T.BODY_W * 0.82))
            story.append(Paragraph("KDA vs CS/min scatter (all games)", ss["Caption"]))
        except Exception:
            pass


# ══════════════════════════════════════════════════════════════════════════════
# MAIN ASSEMBLY
# ══════════════════════════════════════════════════════════════════════════════

def build_report(
    art: dict,
    data: dict,
    legend: dict,
    out_path: str,
    player_name: str = "",
):
    """Assemble all sections into the final PDF."""
    summary = art.get("summary") or {}
    role = (summary.get("focus_role") or "JUNGLE").upper()
    focus_id = art.get("focus_identity") or {}
    focus_puuid = focus_id.get("focus_puuid") or ""
    focus_name = focus_id.get("focus_summonerName") or player_name or "Player"

    if player_name:
        focus_name = player_name

    narr = Narrative(art, role, legend)
    ss = build_styles()
    story = []

    with tempfile.TemporaryDirectory() as td:
        tmpdir = Path(td)

        # 1 Cover
        _sec_cover(story, ss, art, focus_name)
        story.append(PageBreak())

        # 2 Executive Summary
        _sec_executive(story, ss, narr)

        # 3 Performance Scorecard
        story.append(PageBreak())
        _sec_scorecard(story, ss, art, role, legend)

        # 4 Role-specific analysis
        story.append(PageBreak())
        _sec_role_analysis(story, ss, art, role, narr, tmpdir)

        # 5 Objective control
        _sec_objective(story, ss, art, narr)

        # 6 Vision
        story.append(PageBreak())
        _sec_vision(story, ss, art, narr)

        # 7 Champion Pool
        story.append(PageBreak())
        _sec_champion_pool(story, ss, art, legend)

        # 8 Builds
        story.append(PageBreak())
        _sec_builds(story, ss, art, legend)

        # 9 Matchups
        story.append(PageBreak())
        _sec_matchups(story, ss, art)

        # 10 Trends
        story.append(PageBreak())
        _sec_trends(story, ss, art, tmpdir)

        # 11 Consistency
        story.append(PageBreak())
        per_game = load_per_game_rows(data, focus_puuid) if data and focus_puuid else []
        _sec_consistency(story, ss, art, narr, per_game)

        # 12 Per-game log
        if per_game:
            story.append(PageBreak())
            _sec_per_game_highlight(story, ss, per_game, art, legend, tmpdir)

        # 13 Improvement Plan
        story.append(PageBreak())
        _sec_improvement(story, ss, art, role)

        # Build PDF
        d = _doc(out_path)
        d.build(story)

    return out_path


# ══════════════════════════════════════════════════════════════════════════════
# CLI
# ══════════════════════════════════════════════════════════════════════════════

def main():
    ap = argparse.ArgumentParser(description="Generate a comprehensive LoL player report.")
    ap.add_argument("--artifacts", required=True, help="Path to artifacts.json (output of analyze.py)")
    ap.add_argument("--data",      default="",     help="Path to processed_data.json (optional, used for per-game log)")
    ap.add_argument("--legend",    default="",     help="Path to legend_items.json  (optional)")
    ap.add_argument("--rune-legend", default="",   help="Path to legend_runes.json  (optional)")
    ap.add_argument("--out",       required=True,  help="Output PDF path")
    ap.add_argument("--player",    default="",     help="Override player name in report")
    args = ap.parse_args()

    art_path = Path(args.artifacts)
    if not art_path.exists():
        print(f"ERROR: artifacts file not found: {art_path}", file=sys.stderr)
        sys.exit(1)

    print(f"Loading artifacts: {art_path} ({art_path.stat().st_size // 1024} KB)...")
    art = load_json(art_path)

    data: dict = {}
    if args.data:
        dp = Path(args.data)
        if dp.exists():
            print(f"Loading match data: {dp} ({dp.stat().st_size // 1024 // 1024} MB)...")
            try:
                data = load_json(dp)
            except Exception as e:
                print(f"WARNING: could not load match data ({e}); per-game log will be skipped.", file=sys.stderr)
        else:
            print(f"WARNING: data file not found: {dp}; per-game log will be skipped.", file=sys.stderr)

    # Merge item + rune legends
    legend: dict = {}
    for lp_str in [args.legend, args.rune_legend]:
        if lp_str:
            lp = Path(lp_str)
            if lp.exists():
                raw = load_legend(lp)
                if "runes" in raw:
                    legend.update(raw["runes"])
                else:
                    legend.update(raw)

    out_path = args.out
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)

    player_name = args.player or (art.get("focus_identity") or {}).get("focus_summonerName") or "Player"
    print(f"Generating report for: {player_name}...")

    try:
        build_report(art, data, legend, out_path, player_name)
        print(f"[OK] Report written -> {out_path}")
    except Exception as e:
        import traceback
        print(f"ERROR: {e}", file=sys.stderr)
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
